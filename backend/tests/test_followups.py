"""Run summary, rerun with fix verification, analytics by application."""
import asyncio
import time

from test_product import AUTH, FINDING, api, seed_run  # noqa: F401  (api is a fixture)


def test_summary(api):
    seed_run(api, "run1")
    s = api.get("/api/runs/run1/summary").json()
    assert s["completion"] == {"completed": 0, "eligible": 1, "errors": 1, "rate": 0.0}
    assert s["findings"]["by_band"]["high"] == 1 and s["findings"]["top"][0]["id"] == "F-001"
    assert s["stopped_pages"] == [{"page": "product.html", "stopped": 1}] or s["stopped_pages"][0]["stopped"] == 1
    assert "0 of 1 participants completed" in s["verdict"] and "1 critical or high" in s["verdict"]
    assert s["previous"] is None
    assert api.get("/api/runs/nope/summary").status_code == 404


def test_summary_ignores_rejected_findings(api):
    seed_run(api, "run1")
    assert api.patch("/api/runs/run1/findings/F-001/review", json={"status": "rejected", "comment": "not a bug"}).status_code == 200
    s = api.get("/api/runs/run1/summary").json()
    assert s["findings"]["total"] == 0 and "No problems" in s["verdict"]


def test_rerun_and_fix_verification(api):
    seed_run(api, "run1")
    assert api.post("/api/runs/missing/rerun", json={}).status_code == 404
    started = api.post("/api/runs/run1/rerun", json={"version": "v2"})
    assert started.status_code == 202, started.text
    new_id = started.json()["run_id"]
    assert started.json()["rerun_of"] == "run1"
    run = api.get(f"/api/runs/{new_id}").json()
    assert run["request"]["rerun_of"] == "run1" and run["request"]["version"] == "v2"
    assert run["request"]["personas"] == ["first_time", "impatient"]
    # the rerun is still queued: cannot be repeated until it finishes
    assert api.post(f"/api/runs/{new_id}/rerun", json={}).status_code == 409
    assert api.get("/api/runs/run1/fix-verification").status_code == 404  # not a rerun

    store = api.app.state.store
    other = {**FINDING, "id": "F-002", "key": "cart.html|new", "title": "New problem"}

    async def finish():
        await store.update_run(new_id, status="done", finished_at=time.time())
        await store.save_report(new_id, {"models": [], "total_findings": 1, "findings": [other]})

    asyncio.run(finish())
    v = api.get(f"/api/runs/{new_id}/fix-verification").json()
    assert [f["key"] for f in v["fixed"]] == [FINDING["key"]]
    assert [f["key"] for f in v["new"]] == ["cart.html|new"] and v["still_present"] == []
    summary = api.get(f"/api/runs/{new_id}/summary").json()
    assert summary["previous"]["run_id"] == "run1" and summary["rerun_of"] == "run1"


def test_rerun_with_change_note_reaches_briefing(api):
    project = api.post("/api/projects", json={"name": "Acme"}).json()["id"]
    seed_run(api, "run1", project_id=project)
    started = api.post("/api/runs/run1/rerun", json={"change_note": "Checkout button now submits."}).json()
    run = api.get(f"/api/runs/{started['run_id']}").json()
    assert "Checkout button now submits." in run["request"]["briefing"]["text"]


def test_analytics_by_application(api):
    seed_run(api, "run1")
    every = api.get("/api/analytics").json()
    assert every["persona_runs"] == 2 and "Synthetic" not in every["note"]
    demo = api.get("/api/analytics?application_id=demo-shop").json()
    assert demo["filters"]["application_id"] == "demo-shop"
    # seeded run has no journey_snapshot, so it belongs to no registered application
    assert api.get("/api/analytics?application_id=other-app").json()["persona_runs"] == 0


def test_project_notification_settings(api):
    made = api.post("/api/projects", json={"name": "Acme", "notify_emails": ["QA@x.io", "qa@x.io", "pm@x.io"]})
    assert made.status_code == 201 and made.json()["notify_emails"] == ["QA@x.io", "pm@x.io"]
    pid = made.json()["id"]
    assert made.json()["notify_on"] == "both"
    assert api.post("/api/projects", json={"name": "B", "notify_emails": ["nope"]}).status_code == 422
    assert api.patch(f"/api/projects/{pid}", json={"notify_on": "failed"}).json()["notify_on"] == "failed"
    assert api.patch(f"/api/projects/{pid}", json={"notify_emails": ["bad@"]}).status_code == 422


def test_test_email(api, monkeypatch):
    pid = api.post("/api/projects", json={"name": "Acme"}).json()["id"]
    assert api.post(f"/api/projects/{pid}/notify-test").status_code == 400  # no recipients
    api.patch(f"/api/projects/{pid}", json={"notify_emails": ["qa@x.io"]})
    monkeypatch.setenv("MAIL_FROM", "")
    assert api.post(f"/api/projects/{pid}/notify-test").status_code == 503  # not configured
    sent = []

    async def fake(to, subject, text, html):
        sent.append((to, subject))

    from app import notify
    monkeypatch.setenv("MAIL_FROM", "pp@x.io")
    monkeypatch.setenv("SMTP_HOST", "smtp.invalid")
    monkeypatch.setattr(notify, "deliver", fake)
    assert api.post(f"/api/projects/{pid}/notify-test").json() == {"sent_to": ["qa@x.io"]}
    assert sent == [(["qa@x.io"], "[PersonaPilot] Test email")]


def test_run_email_sent_once(api, monkeypatch):
    from app import notify
    pid = api.post("/api/projects", json={"name": "Acme", "notify_emails": ["qa@x.io"], "notify_on": "done"}).json()["id"]
    seed_run(api, "run1", project_id=pid)
    sent = []

    async def fake(to, subject, text, html):
        sent.append((to, subject, text))

    monkeypatch.setenv("MAIL_FROM", "pp@x.io")
    monkeypatch.setenv("SMTP_HOST", "smtp.invalid")
    monkeypatch.setenv("APP_URL", "https://app.example.com")
    monkeypatch.setattr(notify, "deliver", fake)
    store = api.app.state.store
    asyncio.run(notify.send_run_summary(store, "run1"))
    asyncio.run(notify.send_run_summary(store, "run1"))  # analysed again: no second email
    assert len(sent) == 1 and "https://app.example.com/runs/run1" in sent[0][2]
    assert "0 of 1" in sent[0][1]

    async def boom(*a):
        raise RuntimeError("smtp down")

    monkeypatch.setattr(notify, "deliver", boom)
    seed_run(api, "run2", project_id=pid)
    asyncio.run(notify.send_run_summary(store, "run2"))  # never raises; the failure is recorded
    record = asyncio.run(store.get_record("notification", "run2-done"))
    assert record["state"] == "failed" and "smtp down" in record["error"]
    # a project that only wants failures is not emailed about a finished run
    api.patch(f"/api/projects/{pid}", json={"notify_on": "failed"})
    seed_run(api, "run3", project_id=pid)
    sent.clear()
    monkeypatch.setattr(notify, "deliver", fake)
    asyncio.run(notify.send_run_summary(store, "run3"))
    assert sent == []
