"""End to end: real server process, queue worker, mock decider, local store."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

BACKEND = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "PORT": str(port), "RUNS_DIR": str(tmp_path_factory.mktemp("runs")),
           "RUN_TOKEN": "secret", "SUPABASE_URL": "", "SUPABASE_KEY": "", "WORKER_ENABLED": "1"}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                              cwd=BACKEND, env=env)
    client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30)
    try:
        for _ in range(60):
            try:
                client.get("/healthz").raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        yield client
    finally:
        client.close()
        server.terminate()
        server.wait(10)


AUTH = {"X-Run-Token": "secret"}


def test_guards(api):
    assert api.post("/api/runs", json={"decider": "mock"}).status_code == 401
    assert api.post("/api/runs", json={"decider": "mock", "personas": ["nobody"]}, headers=AUTH).status_code == 400
    assert api.post("/api/runs", json={"decider": "mock", "personas": []}, headers=AUTH).status_code == 422
    assert api.post("/api/runs", json={"version": "v2"}, headers=AUTH).status_code == 400
    assert api.get("/api/runs/..%2F..").status_code == 404
    assert api.get("/screenshots/x/y/..%2Frun.json").status_code == 404


def test_full_run(api):
    ids = [api.post("/api/runs", json={"decider": "mock", "journey": "register"}, headers=AUTH).json()["run_id"]
           for _ in range(2)]
    assert len(set(ids)) == 2  # same second, still unique
    run_id = ids[1]
    for _ in range(120):
        run = api.get(f"/api/runs/{run_id}").json()
        if run["status"] in ("done", "failed"):
            break
        time.sleep(1)
    assert run["status"] == "done", run["error"]
    assert [s["outcome"] for s in run["summary"]] == ["completed"] * 3

    timeline = api.get(f"/api/runs/{run_id}/replay").json()
    shot = api.get(timeline[0]["events"][0]["screenshot_url"])
    assert shot.status_code == 200 and shot.content[:2] == b"\xff\xd8"

    found = api.get(f"/api/runs/{run_id}/findings").json()
    first = found["findings"][0]
    assert api.get(first["evidence"][0]["screenshot_url"]).status_code == 200
    url = f"/api/runs/{run_id}/findings/{first['id']}/review"
    assert api.patch(url, json={"status": "accepted"}).status_code == 401
    assert api.patch(url, json={"status": "accepted", "comment": "fix it"}, headers=AUTH).status_code == 200
    assert "**Review:** accepted - fix it" in api.get(f"/api/runs/{run_id}/report").text
    assert api.get(f"/api/runs/{run_id}/metrics").json()["finding_acceptance_rate"] == 100
    listed = next(r for r in api.get("/api/runs").json() if r["run_id"] == run_id)
    assert listed["completed"] == 3 and listed["findings"] == found["total_findings"]
