"""End to end: real server process, queue worker, local store; the LLM is replaced by test doubles."""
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
    server = subprocess.Popen([sys.executable, "tests/fake_server.py"], cwd=BACKEND, env=env)
    client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30, headers={"X-Run-Token": "secret"})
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
NO_AUTH = {"X-Run-Token": ""}


def test_guards(api):
    assert api.post("/api/runs", json={}, headers=NO_AUTH).status_code == 401
    assert api.post("/api/runs", json={"personas": ["nobody"]}, headers=AUTH).status_code == 400
    assert api.post("/api/runs", json={"personas": []}, headers=AUTH).status_code == 422
    assert api.post("/api/runs", json={"version": "v3"}, headers=AUTH).status_code == 400
    assert api.get("/api/runs/..%2F..").status_code == 404
    assert api.get("/screenshots/x/y/..%2Frun.json").status_code == 404


def test_full_run(api):
    ids = [api.post("/api/runs", json={"journey": "register"}, headers=AUTH).json()["run_id"]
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
    assert api.patch(url, json={"status": "accepted"}, headers=NO_AUTH).status_code == 401
    assert api.patch(url, json={"status": "accepted", "comment": "fix it"}, headers=AUTH).status_code == 200
    assert "**Review:** accepted - fix it" in api.get(f"/api/runs/{run_id}/report").text
    assert api.get(f"/api/runs/{run_id}/metrics").json()["finding_acceptance_rate"] == 100
    listed = next(r for r in api.get("/api/runs").json() if r["run_id"] == run_id)
    assert listed["completed"] == 3 and listed["findings"] == found["total_findings"]


def wait_for(api, run_id):
    for _ in range(120):
        run = api.get(f"/api/runs/{run_id}").json()
        if run["status"] in ("done", "failed"):
            assert run["status"] == "done", run["error"]
            return run
        time.sleep(1)
    raise AssertionError("run did not finish")


def test_twin_management(api):
    assert {"first_time", "impatient", "low_vision"} <= {t["id"] for t in api.get("/api/twins").json()}
    body = {"id": "custom", "profile": {"name": "Custom", "goals": {"primary": "buy"}}}
    assert api.post("/api/twins", json=body, headers=NO_AUTH).status_code == 401
    created = api.post("/api/twins", json=body, headers=AUTH)
    assert created.status_code == 201
    custom = created.json()["id"]  # a requested id is combined with the workspace, so it is not simply "custom"
    assert custom != "custom" and custom.startswith("twin_")
    assert api.post("/api/twins", json=body, headers=AUTH).status_code == 409
    assert api.post("/api/twins", json={"profile": {"name": "x"}}, headers=AUTH).status_code == 422
    assert api.get(f"/api/twins/{custom}").json()["current_version"] == 1
    assert len(api.get(f"/api/twins/{custom}/versions").json()) == 1
    assert api.get(f"/api/twins/{custom}/history").json() == api.get(f"/api/twins/{custom}/metrics").json() == []
    assert api.get("/api/twins/nobody").status_code == 404
    for bad in ({"twins": ["nobody"]}, {"twins": [custom], "personas": ["first_time"]}, {"twins": ["../x"]}):
        assert api.post("/api/runs", json={**bad}, headers=AUTH).status_code == 400, bad


def test_twin_runs_validation_and_comparison(api):
    ids = []
    for _ in range(2):
        body = {"journey": "buy", "twins": ["impatient"]}
        ids.append(api.post("/api/runs", json=body, headers=AUTH).json()["run_id"])
        run = wait_for(api, ids[-1])
    assert run["request"]["twin_snapshots"]["impatient"]["persona"]["twin"]["version"] == 1
    history = api.get(f"/api/twins/impatient/history?run_id={ids[0]}").json()
    assert history and all(o["validation_status"] == "pending" for o in history)
    assert api.get(history[0]["evidence_urls"][0]).status_code == 200
    url = f"/api/twins/impatient/observations/{history[0]['id']}/validate"
    assert api.post(url, json={"decision": "accepted"}, headers=NO_AUTH).status_code == 401
    assert api.post(url, json={"decision": "rejected"}, headers=AUTH).status_code == 422
    assert api.post(url, json={"decision": "accepted"}, headers=AUTH).json()["validation_status"] == "accepted"
    assert api.get("/api/twins/impatient/history?status=accepted").json()[0]["id"] == history[0]["id"]
    assert len(api.get("/api/twins/impatient/metrics").json()) == 2
    assert api.get("/api/twins/impatient/proposals").json() == []  # one validated session is not enough
    assert api.post("/api/twins/impatient/proposals/prop_x/decision",
                    json={"decision": "approved", "reason": "r"}, headers=AUTH).status_code == 404
    diff = api.get(f"/api/runs/{ids[0]}/compare/{ids[1]}").json()
    assert diff["comparable"] and diff["twins"][0]["delta"]["interaction_count"] == 0
    assert diff["twins"][0]["b"]["history_patterns_applied"] == 0
