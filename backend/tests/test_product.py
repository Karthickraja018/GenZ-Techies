"""Projects, review history, CSV, twin editing, dashboard, analytics, and the v1/v2 demo shop."""
import asyncio
import csv
import io
import time

import pytest
from fastapi.testclient import TestClient
from playwright.async_api import async_playwright

from app import config, findings, insights
from app.agent.agent import run_persona
from app.agent.deciders import MockDecider
from app.findings import reviews as review_log
from run_agent import serve_shop

AUTH = {"X-Run-Token": "secret"}
NO_AUTH = {"X-Run-Token": ""}


@pytest.fixture
def api(tmp_path, monkeypatch):
    for name, value in {"RUNS_DIR": str(tmp_path), "RUN_TOKEN": "secret", "SUPABASE_URL": "", "SUPABASE_KEY": "",
                        "WORKER_ENABLED": "0"}.items():
        monkeypatch.setenv(name, value)
    from app.main import app
    with TestClient(app, headers=AUTH) as client:
        yield client


FINDING = {"id": "F-001", "rule": "dead_end", "title": "=1+1 does not work", "category": "friction",
           "severity": "high", "source": "rule", "journey": "buy", "page": "product.html", "personas": ["first_time"],
           "detail": "failed", "evidence": [{"persona": "first_time", "screenshot": "first_time/step_01.jpg",
                                              "step": 1, "url": "product.html"}],
           "explanation": "a, \"quoted\" reason", "suggested_fix": "fix", "business_impact_note": "hypothesis",
           "priority": 70.0, "priority_band": "high", "review_status": "pending"}


def seed_run(api, run_id="run1", project_id=None):
    """A finished run with one blocked and one failed (our error) persona."""
    store = api.app.state.store

    async def go():
        now = time.time()
        await store.create_run({
            "id": run_id, "status": "done", "created_at": now, "finished_at": now, "error": None, "finding_count": 1,
            "claimed_by": "t", "heartbeat_at": now,
            "request": {"journey": "buy", "version": "v1", "decider": "mock", "project_id": project_id,
                        "personas": ["first_time", "impatient"]},
            "summary": [{"persona": "first_time", "journey": "buy", "outcome": "blocked", "reason": "stuck",
                         "steps": 2, "duration_s": 3},
                        {"persona": "impatient", "journey": "buy", "outcome": "error", "reason": "LLM down",
                         "steps": 1, "duration_s": 1}]})
        for pid, outcome, pages in (("first_time", "blocked", ["index", "product"]), ("impatient", "error", ["index"])):
            await store.save_persona_run(run_id, {"persona": pid, "journey": "buy", "outcome": outcome,
                                                  "reason": "r", "steps": len(pages), "duration_s": 2, "a11y": {}})
            for i, page in enumerate(pages, 1):
                await store.add_step(run_id, pid, {"step": i, "action": "click",
                                                   "url": f"http://x/shop/v1/{page}.html"})
        await store.save_report(run_id, {"text_mode": "templates", "total_findings": 1, "findings": [dict(FINDING)]})

    asyncio.run(go())


def test_projects(api):
    assert api.post("/api/projects", json={"name": "Acme"}, headers=NO_AUTH).status_code == 401
    created = api.post("/api/projects", json={"name": " Acme ", "client_label": "Acme Ltd"}, headers=AUTH)
    assert created.status_code == 201 and created.json()["name"] == "Acme"
    pid = created.json()["id"]
    assert api.post("/api/projects", json={"name": "ACME"}, headers=AUTH).status_code == 409
    assert api.post("/api/projects", json={"name": "   "}, headers=AUTH).status_code == 422
    assert api.get("/api/projects/prj_missing").status_code == 404
    assert api.post("/api/runs", json={"decider": "mock", "project_id": "prj_missing"}, headers=AUTH).status_code == 400

    run = api.post("/api/runs", json={"decider": "mock", "project_id": pid}, headers=AUTH).json()
    seed_run(api, "other")
    assert [r["run_id"] for r in api.get(f"/api/runs?project_id={pid}").json()] == [run["run_id"]]
    assert api.get(f"/api/projects/{pid}").json()["run_count"] == 1

    edited = api.patch(f"/api/projects/{pid}", json={"description": "d", "archived": True}, headers=AUTH).json()
    assert edited["archived"] and edited["name"] == "Acme"
    assert api.get("/api/projects").json() == []
    assert [p["id"] for p in api.get("/api/projects?include_archived=true").json()] == [pid]
    assert api.post("/api/runs", json={"decider": "mock", "project_id": pid}, headers=AUTH).status_code == 400
    assert len(api.get(f"/api/runs?project_id={pid}").json()) == 1  # history survives archiving


def test_review_history_is_append_only_and_exported(api):
    seed_run(api)
    url = "/api/runs/run1/findings/F-001/review"
    api.patch(url, json={"status": "rejected", "comment": "not a bug", "reviewer": "ana"}, headers=AUTH)
    api.patch(url, json={"status": "pending", "reviewer": "ben"}, headers=AUTH)
    api.patch(url, json={"status": "accepted", "comment": "reproduced", "reviewer": "cy"}, headers=AUTH)
    finding = api.get("/api/runs/run1/findings").json()["findings"][0]
    assert finding["review_status"] == "accepted" and finding["reviewer"] == "cy"
    assert [h["status"] for h in finding["review_history"]] == ["rejected", "pending", "accepted"]
    assert finding["review_history"][0]["comment"] == "not a bug"

    response = api.get("/api/runs/run1/findings.csv")
    assert "attachment" in response.headers["content-disposition"]
    (row,) = csv.DictReader(io.StringIO(response.text))
    assert row["title"] == "'=1+1 does not work"  # not executed as a spreadsheet formula
    assert row["explanation"] == 'a, "quoted" reason' and row["review_status"] == "accepted"


def test_review_saved_before_history_existed_is_kept():
    old = {"status": "accepted", "comment": "", "reviewer": "ux", "at": 1.0}
    new = review_log.append(old, {**old, "status": "rejected", "at": 2.0})
    assert [h["status"] for h in new["history"]] == ["accepted", "rejected"] and new["status"] == "rejected"


def test_twin_editing_appends_a_version(api):
    twin = api.get("/api/twins/first_time").json()
    profile = {**twin["profile"], "description": "changed"}
    body = {"profile": profile, "change_reason": "clarified", "expected_version": 1}
    assert api.patch("/api/twins/first_time", json=body, headers=NO_AUTH).status_code == 401
    assert api.patch("/api/twins/first_time", json=body, headers=AUTH).json()["current_version"] == 2
    assert api.patch("/api/twins/first_time", json=body, headers=AUTH).status_code == 409  # stale
    body["expected_version"] = 2
    assert api.patch("/api/twins/first_time", json=body, headers=AUTH).status_code == 400  # no change
    first, second = api.get("/api/twins/first_time/versions").json()
    assert first["profile"] == twin["profile"] and second["change_reason"] == "edited: clarified"


def test_dashboard_and_analytics(api):
    empty = api.get("/api/dashboard").json()
    assert empty["runs"]["total"] == 0 and empty["warnings"] == [] and empty["twins"] == 3
    assert api.get("/api/analytics").json()["completion_rate"] is None  # no data is not zero

    pid = api.post("/api/projects", json={"name": "Shop"}, headers=AUTH).json()["id"]
    seed_run(api, "run1", pid)
    board = api.get(f"/api/dashboard?project_id={pid}").json()
    assert board["runs"]["persona_outcomes"] == {"completed": 0, "abandoned": 0, "blocked": 1, "error": 1}
    assert board["findings"]["by_review"]["pending"] == 1 and board["pending_findings"][0]["id"] == "F-001"
    api.patch("/api/runs/run1/findings/F-001/review", json={"status": "accepted"}, headers=AUTH)
    board = api.get("/api/dashboard").json()
    assert board["pending_findings"] == [] and board["findings"]["by_review"]["accepted"] == 1
    assert {"review", "run_done", "project_created"} <= {a["type"] for a in board["activity"]}
    assert api.get("/api/dashboard?project_id=prj_other").json()["runs"]["total"] == 0

    stats = api.get("/api/analytics?journey=buy").json()
    assert stats["eligible"] == 1 and stats["completion_rate"] == 0  # the error run is excluded
    (heat,) = stats["heatmaps"]
    assert heat["eligible_persona_runs"] == 1
    assert [(p["page"], p["reached"], p["stopped"]) for p in heat["pages"]] == [("index.html", 1, 0),
                                                                                ("product.html", 1, 1)]
    assert heat["pages"][1]["contributors"][0]["run_id"] == "run1"
    only_error = api.get("/api/analytics?persona=impatient").json()
    assert only_error["completion_rate"] is None and only_error["heatmaps"][0]["pages"] == []
    assert api.get("/api/analytics?version=v2").json()["runs_counted"] == 0
    assert api.get("/api/analytics?journey=nope").json()["runs_counted"] == 0  # custom journey ids are free-form
    assert api.get("/api/analytics?journey=../x").status_code == 422


def test_dashboard_survives_missing_record_storage(api):
    from app.store import StoreError

    async def broken(kind):
        raise StoreError("relation records does not exist")

    api.app.state.store.list_records = broken
    board = asyncio.run(insights.dashboard(api.app.state.store))
    assert board["projects"] is None and "003" in board["warnings"][0]


def _walk(shop: str, journey: str) -> list[dict]:
    async def main():
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            try:
                async def ignore(*args):
                    pass

                return [await run_persona(browser, persona, config.journeys()[journey], MockDecider(), shop, ignore,
                                          ignore) for persona in config.personas().values()]
            finally:
                await browser.close()

    return asyncio.run(main())


@pytest.mark.parametrize("journey", ["register", "buy"])
def test_v2_fixes_are_measurable(journey):
    """DEMO-01..07: the same personas and journey, run on both versions of the shop."""
    base = serve_shop()
    results = {v: _walk(f"{base}/{v}", journey) for v in ("v1", "v2")}
    assert [r["outcome"] for r in results["v2"]] == ["completed"] * 3, [r["reason"] for r in results["v2"]]
    reports = {v: asyncio.run(findings.build(r, config.journeys())) for v, r in results.items()}
    rules = {v: {f["rule"] for f in report["findings"]} for v, report in reports.items()}
    assert rules["v2"] == set(), [(f["rule"], f["title"], f["detail"]) for f in reports["v2"]["findings"]]
    expected = {"register": {"axe:color-contrast", "small_target"},
                "buy": {"no_feedback", "too_many_steps", "repeated_info", "axe:color-contrast", "small_target"}}
    assert expected[journey] <= rules["v1"], rules["v1"]
    if journey == "buy":  # fewer pages: the review-only step and the repeated address are gone
        assert results["v2"][0]["steps"] < next(r for r in results["v1"] if r["outcome"] == "completed")["steps"]
