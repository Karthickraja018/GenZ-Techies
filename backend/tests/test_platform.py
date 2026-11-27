"""Accounts and workspaces, external targets, network evidence, tester knowledge, clusters, exports.

Runs execute in-process (worker off) against the local demo shop with mock decisions, so the tests are
deterministic and need no API key. A fake gateway stands in where the LLM is involved.
"""
import asyncio
import json
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import aggregate, integrations, knowledge, security
from app.agent.deciders import LLMDecider
from app.agent.network import Recorder, sanitize_url
from app.behaviour.models import TwinProfile
from app.llm.gateway import Meta
from app.pipeline import execute_run
from run_agent import serve_shop

SHOP = serve_shop()


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name, value in {"RUNS_DIR": str(tmp_path), "RUN_TOKEN": "", "SUPABASE_URL": "", "SUPABASE_KEY": "",
                        "WORKER_ENABLED": "0", "ALLOW_PRIVATE_TARGETS": "1", "SECRET_KEY": "test-secret",
                        "GEMINI_API_KEY": "", "GROQ_API_KEY": "", "ALLOW_SIGNUP": "1"}.items():
        monkeypatch.setenv(name, value)
    from app.api import auth
    auth._failures.clear()
    from app.main import app
    with TestClient(app) as c:
        yield c


def signup(client, email, name="Tester", **extra) -> dict:
    r = client.post("/api/auth/register", json={"email": email, "password": "correct horse", "name": name, **extra})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['token']}"} | ({"X-Workspace": extra["ws"]} if "ws" in extra else {})


def run_now(client, run_id: str):
    """What the worker does: claim the queued run and execute it."""
    store = client.app.state.store

    async def go():
        run = await store.claim_run("test")
        assert run and run["id"] == run_id
        await execute_run(store, run, client.app.state.gateway, f"{SHOP}/{run['request']['version']}")

    asyncio.run(go())
    return client.get(f"/api/runs/{run_id}", headers=HEADERS[0]).json()


HEADERS = [{}]


def start(client, headers, **body):
    HEADERS[0] = headers
    r = client.post("/api/runs", json={"decider": "mock", **body}, headers=headers)
    assert r.status_code == 202, r.text
    return r.json()["run_id"]


# --- accounts and workspaces ---

def test_accounts_roles_and_isolation(client):
    assert client.get("/api/projects").status_code == 401
    alice = signup(client, "alice@example.com", "Alice", workspace_name="Agency A")
    me = client.get("/api/auth/me", headers=alice).json()
    assert me["workspace_id"] == "default" and me["role"] == "owner"  # first account owns the default workspace
    assert client.post("/api/auth/register", json={"email": "ALICE@example.com", "password": "another pw",
                                                   "name": "x"}).status_code == 409
    assert client.post("/api/auth/register", json={"email": "bad", "password": "longenough", "name": "x"}).status_code == 422

    bob = signup(client, "bob@example.com", "Bob")
    assert client.get("/api/auth/me", headers=bob).json()["workspace_id"].startswith("ws_")
    project = client.post("/api/projects", json={"name": "Shop"}, headers=alice).json()
    assert client.get(f"/api/projects/{project['id']}", headers=bob).status_code == 404
    assert client.get("/api/projects", headers=bob).json() == []
    alice_twins = {t["id"] for t in client.get("/api/twins", headers=alice).json()}
    bob_twins = {t["id"] for t in client.get("/api/twins", headers=bob).json()}
    assert alice_twins == {"first_time", "low_vision", "impatient"} and not alice_twins & bob_twins
    assert client.get("/api/twins/first_time", headers=bob).status_code == 404

    # invitation: single use, chosen role; viewers cannot write
    code = client.post("/api/workspaces/current/invites", json={"role": "viewer"}, headers=alice).json()["code"]
    assert client.post("/api/workspaces/current/invites", json={"role": "member"}, headers=bob | {"X-Workspace": "default"}
                       ).status_code == 403
    carol = signup(client, "carol@example.com", "Carol", invite_code=code)
    assert client.post("/api/auth/register", json={"email": "dan@example.com", "password": "longenough", "name": "D",
                                                   "invite_code": code}).status_code == 400
    assert client.get("/api/projects", headers=carol).json()[0]["id"] == project["id"]
    assert client.post("/api/projects", json={"name": "X"}, headers=carol).status_code == 403
    members = client.get("/api/workspaces/current", headers=alice).json()["members"]
    carol_id = next(m["user_id"] for m in members if m["name"] == "Carol")
    assert client.patch(f"/api/workspaces/current/members/{carol_id}", json={"role": "member"}, headers=alice).is_success
    assert client.post("/api/projects", json={"name": "X"}, headers=carol).status_code == 201
    alice_id = next(m["user_id"] for m in members if m["name"] == "Alice")
    assert client.patch(f"/api/workspaces/current/members/{alice_id}", json={"role": "member"},
                        headers=alice).status_code == 400  # last owner

    # a second workspace for Bob; X-Workspace picks it, foreign ones are refused
    second = client.post("/api/workspaces", json={"name": "Side"}, headers=bob).json()
    assert client.get("/api/auth/me", headers=bob | {"X-Workspace": second["id"]}).json()["workspace_id"] == second["id"]
    assert client.get("/api/projects", headers=bob | {"X-Workspace": "default"}).status_code == 403

    # sessions: wrong password, lockout, logout
    assert client.post("/api/auth/login", json={"email": "bob@example.com", "password": "nope"}).status_code == 401
    good = client.post("/api/auth/login", json={"email": "BOB@example.com", "password": "correct horse"})
    assert good.status_code == 200
    token = {"Authorization": f"Bearer {good.json()['token']}"}
    client.post("/api/auth/logout", headers=token)
    assert client.get("/api/auth/me", headers=token).status_code == 401
    for _ in range(5):
        client.post("/api/auth/login", json={"email": "carol@example.com", "password": "wrong"})
    assert client.post("/api/auth/login", json={"email": "carol@example.com", "password": "correct horse"}).status_code == 429

    # profile and password change need the current password
    assert client.patch("/api/auth/me", json={"new_password": "new password", "current_password": "x"},
                        headers=alice).status_code == 400
    assert client.patch("/api/auth/me", json={"name": "Alice A."}, headers=alice).json()["user"]["name"] == "Alice A."

    log = client.get("/api/audit", headers=alice).json()
    assert {"account.created", "project.created", "member.invited", "member.role_changed"} <= {e["action"] for e in log}
    assert "correct horse" not in json.dumps(log) and code not in json.dumps(log)
    stored = json.dumps(asyncio.run(client.app.state.store.list_records("user")))
    assert "correct horse" not in stored and "scrypt$" in stored


def test_url_safety_and_secrets(monkeypatch):
    monkeypatch.delenv("ALLOW_PRIVATE_TARGETS", raising=False)
    for url in ("http://127.0.0.1/", "http://localhost:8000", "http://10.0.0.5", "http://169.254.169.254/latest",
                "http://[::1]/", "http://192.168.1.1", "http://0.0.0.0", "http://shop.internal/"):
        with pytest.raises(security.UnsafeURL):
            asyncio.run(security.check_url(url))
    for url in ("ftp://example.com", "file:///etc/passwd", "https://user:pw@example.com", "javascript:alert(1)"):
        with pytest.raises(security.UnsafeURL):
            security.check_url_shape(url)
    asyncio.run(security.check_url("https://93.184.216.34/shop"))  # a public address literal
    guard = security.HostGuard()
    assert asyncio.run(guard.allows("data:text/plain,x"))
    assert not asyncio.run(guard.allows("http://127.0.0.1:9/x")) and guard.blocked
    assert not asyncio.run(security.preflight("http://127.0.0.1:9/"))["ok"]

    monkeypatch.setenv("SECRET_KEY", "k1")
    sealed = security.encrypt("jira-token-123456")
    assert "jira-token" not in sealed and security.decrypt(sealed) == "jira-token-123456"
    tampered = sealed[:-4] + ("AAAA" if sealed[-4:] != "AAAA" else "BBBB")
    with pytest.raises(ValueError):
        security.decrypt(tampered)
    monkeypatch.setenv("SECRET_KEY", "k2")
    with pytest.raises(ValueError):
        security.decrypt(sealed)
    assert security.mask("jira-token-123456") == "••••••••3456"
    link = security.sign("/screenshots/r/p/s.jpg")
    exp, sig = link.split("exp=")[1].split("&sig=")
    assert security.verify("/screenshots/r/p/s.jpg", exp, sig)
    assert not security.verify("/screenshots/r/p/other.jpg", exp, sig)


def test_redaction_and_listener_isolation():
    url = sanitize_url("https://user:pw@shop.test/pay?card=4242424242424242&email=a@b.c&id=7&token=xyz#frag")
    assert "4242" not in url and "a@b.c" not in url and "xyz" not in url and "pw" not in url and "frag" not in url
    assert "id=7" in url
    rec = Recorder("p")
    rec._guard(lambda _: 1 / 0)(None)
    assert rec.errors == 1  # telemetry failure is counted, never raised


# --- the demo shop run through the API: network evidence and server ground truth ---

def test_repeated_submit_is_confirmed_by_the_server_and_fixed_in_v2(client):
    alice = signup(client, "a@example.com")
    v1 = run_now(client, start(client, alice, journey="buy", version="v1", personas=["first_time"]))
    assert v1["status"] == "done", v1["error"]
    found = client.get(f"/api/runs/{v1['run_id']}/findings", headers=alice).json()["findings"]
    submit = next(f for f in found if f["rule"] == "repeated_submit")
    assert submit["extra"]["duplicate"] == "confirmed" and submit["extra"]["ground_truth"]["orders"] >= 2
    assert submit["severity"] == "critical" and "stayed enabled" in submit["detail"]
    first_click = submit["extra"]["clicks"][0]
    timeline = submit["extra"]["timeline"]
    assert len(timeline) >= 2 and timeline[0]["sent_after_first_click_ms"] < timeline[1]["sent_after_first_click_ms"]
    assert any(f["rule"] == "delayed_feedback" for f in found)

    events = client.get(f"/api/runs/{v1['run_id']}/network-events?persona=first_time", headers=alice).json()
    posts = [e for e in events if e["type"] == "request" and e["method"] == "POST"]
    assert len(posts) >= 2 and all(e["step"] in submit["extra"]["clicks"] for e in posts)
    assert [e["t"] for e in events] == sorted(e["t"] for e in events)
    dump = json.dumps(events)
    assert "4242" not in dump and "cookie" not in dump.lower() and "authorization" not in dump.lower()
    sequence = client.get(f"/api/runs/{v1['run_id']}/interactions/first_time-s{first_click}", headers=alice).json()
    kinds = [e["kind"] for e in sequence["sequence"]]
    assert kinds[0] == "action" and "network" in kinds
    replay = client.get(f"/api/runs/{v1['run_id']}/replay", headers=alice).json()[0]
    assert replay["ground_truth"]["orders"] >= 2 and all("at" in e for e in replay["events"])

    v2 = run_now(client, start(client, alice, journey="buy", version="v2", personas=["first_time"]))
    rules = {f["rule"] for f in client.get(f"/api/runs/{v2['run_id']}/findings", headers=alice).json()["findings"]}
    assert not rules & {"repeated_submit", "delayed_feedback", "no_feedback"}, rules
    assert client.get(f"/api/runs/{v2['run_id']}/replay", headers=alice).json()[0]["ground_truth"]["orders"] == 1

    # signed screenshot links; without a signature the caller must be signed in to that workspace
    shot = replay["events"][0]["screenshot_url"]
    assert client.get(shot).status_code == 200
    bare = shot.split("?")[0]
    assert client.get(bare).status_code == 401 and client.get(bare, headers=alice).status_code == 200
    assert client.get(bare + "?exp=9999999999&sig=0000").status_code == 401
    other = signup(client, "o@example.com")
    assert client.get(bare, headers=other).status_code == 404

    diff = client.get(f"/api/runs/{v1['run_id']}/compare/{v2['run_id']}", headers=alice).json()
    assert any("shop version differs" in w for w in diff["warnings"])
    assert any(f["rule"] == "repeated_submit" for f in diff["findings"]["only_in_a"])

    metrics = client.get(f"/api/runs/{v1['run_id']}/metrics", headers=alice).json()
    assert metrics["accessibility"]["failed"] and metrics["accessibility"]["passed"]
    pdf = client.get(f"/api/runs/{v1['run_id']}/report.pdf", headers=alice)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    md = client.get(f"/api/runs/{v1['run_id']}/report", headers=alice).text
    assert "## Accessibility checks" in md and "## Checks run" in md and "application version **v1**" in md


def test_keyboard_walk_and_planted_v1_accessibility_defects(client):
    alice = signup(client, "k@example.com")
    run = run_now(client, start(client, alice, journey="buy", version="v1", personas=["low_vision"]))
    found = client.get(f"/api/runs/{run['run_id']}/findings", headers=alice).json()["findings"]
    rules = {(f["rule"], f["page"]) for f in found}
    assert ("keyboard_unreachable", "cart.html") in rules  # the clickable 'Apply coupon' div
    assert ("axe:button-name", "product.html") in rules  # the icon-only button
    assert any(r == "focus_invisible" for r, _ in rules)
    persona = asyncio.run(client.app.state.store.get_persona_runs(run["run_id"]))[0]
    walk = next(v for u, v in persona["keyboard"].items() if u.endswith("cart.html"))
    assert walk["tab_stops"] >= 3 and walk["unreachable"][0]["name"] == "Apply coupon"


# --- external applications and custom journeys ---

def test_external_application_custom_journey_and_cancellation(client):
    alice = signup(client, "e@example.com")
    bad = client.post("/api/applications", json={"name": "x", "environments": [{"name": "s", "base_url": "ftp://x"}]},
                      headers=alice)
    assert bad.status_code == 422
    app = client.post("/api/applications", headers=alice, json={
        "name": "Shop as an external site", "environments": [{"name": "Staging", "base_url": f"{SHOP}/v1"}]}).json()
    journey = {"name": "Sign up", "application_id": app["id"], "goal": "Create an account on the shop.",
               "start_path": "register.html", "success": {"url_contains": "index.html", "text_contains": "Gear up"},
               "test_data": {"name": "Test User", "email": "t@example.com", "password": "Passw0rd!x"}, "max_steps": 12}
    created = client.post("/api/journeys", json=journey, headers=alice).json()
    assert created["version"] == 1 and created["source"] == "custom"
    assert client.post("/api/journeys", json={**journey, "start_path": "https://evil.test/"}, headers=alice).status_code == 422
    edited = client.patch(f"/api/journeys/{created['id']}", headers=alice,
                          json={**journey, "goal": "Create an account, then see the catalogue.",
                                "change_reason": "clearer goal", "expected_version": 1}).json()
    assert edited["version"] == 2
    assert client.patch(f"/api/journeys/{created['id']}", headers=alice, json={**journey, "change_reason": "x",
                                                                               "expected_version": 1}).status_code == 409
    history = client.get(f"/api/journeys/{created['id']}", headers=alice).json()["history"]
    assert [h["version"] for h in history] == [1, 2] and history[0]["goal"] == journey["goal"]
    copy = client.post(f"/api/journeys/{created['id']}/duplicate", headers=alice).json()
    assert copy["id"] != created["id"] and copy["version"] == 1

    check = client.post(f"/api/applications/{app['id']}/environments/staging/check?path=register.html", headers=alice)
    assert check.json()["ok"] and check.json()["status"] == 200
    common = {"journey": created["id"], "application_id": app["id"], "environment_id": "staging", "version": "1.4.0",
              "personas": ["first_time"]}
    assert client.post("/api/runs", json={**common, "journey": "buy", "decider": "mock"}, headers=alice).status_code == 400
    assert client.post("/api/runs", json={**common, "environment_id": "prod", "decider": "mock"},
                       headers=alice).status_code == 400
    run = run_now(client, start(client, alice, **common))
    assert run["status"] == "done", run["error"]
    assert run["summary"][0]["outcome"] == "completed"
    assert run["request"]["journey_snapshot"]["version"] == 2 and run["request"]["target"]["preflight"]["ok"]
    assert run["request"]["version"] == "1.4.0"

    # unreachable environment: refused before anything is queued
    client.patch(f"/api/applications/{app['id']}", headers=alice,
                 json={"environments": [{"name": "Staging", "base_url": "http://127.0.0.1:9"}]})
    before = len(client.get("/api/runs", headers=alice).json())
    refused = client.post("/api/runs", json={**common, "decider": "mock"}, headers=alice)
    assert refused.status_code == 400 and "preflight failed" in refused.json()["detail"]
    assert len(client.get("/api/runs", headers=alice).json()) == before

    client.post(f"/api/journeys/{created['id']}/status", json={"active": False}, headers=alice)
    assert all(j["id"] != created["id"] for j in client.get("/api/journeys", headers=alice).json())
    assert client.post("/api/runs", json={**common, "decider": "mock"}, headers=alice).status_code == 400

    # cancel a queued run, then a running one: evidence recorded so far is kept
    queued = start(client, alice, journey="buy", version="v1", personas=["first_time"])
    assert client.post(f"/api/runs/{queued}/cancel", headers=alice).json()["cancel_requested"]
    assert client.get(f"/api/runs/{queued}", headers=alice).json()["status"] == "cancelled"
    assert client.post(f"/api/runs/{queued}/cancel", headers=alice).status_code == 409
    running = start(client, alice, journey="buy", version="v1", personas=["first_time", "low_vision"])
    worker = threading.Thread(target=run_now, args=(client, running))
    worker.start()
    store = client.app.state.store
    for _ in range(200):
        steps = asyncio.run(store.get_persona_runs(running))
        if steps and len(steps[0]["events"]) >= 2:
            break
        time.sleep(0.1)
    assert client.post(f"/api/runs/{running}/cancel", headers=alice).status_code == 200
    worker.join(120)
    final = client.get(f"/api/runs/{running}", headers=alice).json()
    assert final["status"] == "cancelled"
    outcomes = {s["persona"]: (s["outcome"], s["reason"]) for s in final["summary"]}
    assert outcomes["first_time"] == ("error", "run cancelled") and "before" in outcomes["low_vision"][1]
    assert asyncio.run(store.get_persona_runs(running))[0]["events"]  # earlier steps survive


# --- tester knowledge across days ---

def test_day1_knowledge_reaches_the_day2_run_and_issue_continuity(client):
    alice = signup(client, "d@example.com", "Asha")
    p1 = client.post("/api/projects", json={"name": "Client A"}, headers=alice).json()["id"]
    p2 = client.post("/api/projects", json={"name": "Client B"}, headers=alice).json()["id"]
    day1 = run_now(client, start(client, alice, journey="buy", version="v1", personas=["first_time"], project_id=p1))
    found = client.get(f"/api/runs/{day1['run_id']}/findings", headers=alice).json()["findings"]
    submit = next(f for f in found if f["rule"] == "repeated_submit")
    target = next(f for f in found if f["rule"] == "small_target")

    note = client.post(f"/api/projects/{p1}/knowledge", headers=alice, json={
        "item_type": "tester_note", "title": "Checkout confirmation is late",
        "content": "After pressing OK nothing happens for about 2 seconds; repro on v1."}).json()
    issue = client.post(f"/api/projects/{p1}/knowledge", headers=alice, json={
        "item_type": "known_issue", "title": "Double orders on slow checkout", "content": "OK can be pressed twice.",
        "run_id": day1["run_id"], "finding_id": submit["id"], "owner": "dev team"}).json()
    assert issue["finding_key"] == submit["key"] and issue["status"] == "open" and issue["app_version"] == "v1"
    client.post(f"/api/projects/{p1}/knowledge", headers=alice, json={
        "item_type": "handoff", "title": "For tomorrow", "content": "Re-test checkout after the fix."})
    assert client.patch(f"/api/runs/{day1['run_id']}/findings/{target['id']}/review", headers=alice,
                        json={"status": "rejected"}).status_code == 422
    client.patch(f"/api/runs/{day1['run_id']}/findings/{target['id']}/review", headers=alice,
                 json={"status": "rejected", "comment": "Design system size, accepted risk"})
    finding_note = client.post(f"/api/runs/{day1['run_id']}/findings/{submit['id']}/notes", headers=alice,
                               json={"content": "Seen by QA too"}).json()
    assert finding_note["project_id"] == p1 and finding_note["finding_id"] == submit["id"]
    linked_items = client.get(f"/api/runs/{day1['run_id']}/findings/{submit['id']}/notes", headers=alice).json()
    assert {i["id"] for i in linked_items} == {issue["id"], finding_note["id"]}  # everything linked to the finding

    # Day 2: the briefing is built from Day 1 knowledge, bounded and source-linked
    day2_id = start(client, alice, journey="buy", version="v1", personas=["first_time"], project_id=p1)
    brief = client.get(f"/api/runs/{day2_id}/briefing", headers=alice).json()
    kinds = {i["kind"] for i in brief["items"]}
    assert {"handoff", "known_issue", "tester_note", "rejected_finding"} <= kinds
    assert brief["items"][0]["kind"] == "handoff" and brief["chars"] <= knowledge.MAX_BRIEFING_CHARS
    assert "Design system size" in brief["text"] and note["title"] in brief["text"]
    day2 = run_now(client, day2_id)
    found2 = client.get(f"/api/runs/{day2['run_id']}/findings", headers=alice).json()["findings"]
    again = next(f for f in found2 if f["rule"] == "repeated_submit")
    assert again["known_issue"]["id"] == issue["id"] and again["known_issue"]["confidence"] == 0.9
    small = next(f for f in found2 if f["key"] == target["key"])
    assert small["previously_rejected"]["reason"] == "Design system size, accepted risk"
    assert small["previously_rejected"]["same_version"] and small["review_status"] == "pending"  # not suppressed
    linked = client.get(f"/api/knowledge/{issue['id']}", headers=alice).json()
    assert {e["run_id"] for e in linked["evidence"]} == {day1["run_id"], day2["run_id"]}

    # another project never sees it
    other = start(client, alice, journey="buy", version="v1", personas=["first_time"], project_id=p2)
    assert client.get(f"/api/runs/{other}/briefing", headers=alice).json()["items"] == []
    client.post(f"/api/runs/{other}/cancel", headers=alice)

    # fixed is a claim; verified needs a run where the issue was absent, or explicit confirmation
    client.patch(f"/api/knowledge/{issue['id']}", headers=alice, json={"status": "fixed", "reason": "PR 42 merged"})
    assert client.patch(f"/api/knowledge/{issue['id']}", headers=alice,
                        json={"status": "verified", "reason": "looks fine"}).status_code == 400
    v2 = run_now(client, start(client, alice, journey="buy", version="v2", personas=["first_time"], project_id=p1))
    absent = client.get(f"/api/knowledge/{issue['id']}", headers=alice).json()["absent_in"]
    assert absent[-1]["run_id"] == v2["run_id"]
    assert client.patch(f"/api/knowledge/{issue['id']}", headers=alice, json={
        "status": "verified", "reason": "not seen on v2", "verification_run_id": day2["run_id"]}).status_code == 400
    verified = client.patch(f"/api/knowledge/{issue['id']}", headers=alice, json={
        "status": "verified", "reason": "not seen on v2", "verification_run_id": v2["run_id"]}).json()
    assert verified["status"] == "verified" and [r["changes"]["status"] for r in verified["revisions"]] == [
        ["open", "fixed"], ["fixed", "verified"]]

    hits = client.get(f"/api/projects/{p1}/search?q=checkout", headers=alice).json()
    assert {"tester_note", "known_issue"} <= {h["type"] for h in hits}
    assert client.get(f"/api/projects/{p2}/search?q=checkout", headers=alice).json() == []
    summary = client.get(f"/api/projects/{p1}/summary", headers=alice).json()
    assert summary["findings"]["rejected"] == 1 and len(summary["runs"]) == 3
    assert summary["status_changes"][0]["to"] == "verified" and "issues marked fixed or verified" in summary["text"]
    assert any(w["type"] == "handoff" for w in summary["open_work"])
    issues = client.get(f"/api/projects/{p1}/known-issues", headers=alice).json()
    assert [i["id"] for i in issues] == [issue["id"]]
    recurring = client.get(f"/api/projects/{p1}/recurring-issues", headers=alice).json()
    assert any(r["runs"] >= 2 for r in recurring)
    everything = client.get(f"/api/findings?project_id={p1}&status=rejected", headers=alice).json()
    assert [f["id"] for f in everything] == [target["id"]]


class FakeGateway:
    """Records prompts; answers each schema with a fixed, valid reply."""

    def __init__(self):
        self.calls = []

    async def aclose(self):
        pass

    def available(self, role):
        return [object()]

    async def complete(self, role, schema, system, prompt, **kwargs):
        self.calls.append((role, prompt))
        if schema is TwinProfile:
            return schema.model_validate({"name": "Hurried parent", "goals": {"primary": "buy quickly"},
                                          "browser": {"zoom": 1.5}}), Meta("fake", "fake-model", 10, 1)
        if schema is aggregate.ClusterTexts:
            ids = [c["id"] for c in json.loads(prompt)]
            return schema.model_validate({"clusters": [{"id": i, "root_cause_hypothesis": "Hypothesis: slow API.",
                                                        "recommendation": "Disable the button."} for i in ids]}), \
                Meta("fake", "fake-model", 20, 1)
        return schema.model_validate({"action": "wait", "reason": "x"}), Meta("fake", "fake-model", 5, 1)


def test_briefing_reaches_the_llm_prompt():
    gateway = FakeGateway()
    brief = {"text": knowledge.HEADER + "\n- [known issue, open] Double orders", "items": [{}]}
    persona = {"id": "p", "name": "n", "briefing": brief}
    state = {"url": "http://x/a.html", "title": "t", "text": "", "elements": [], "errors": []}
    action, meta = asyncio.run(LLMDecider(gateway).decide(persona, {"goal": "g", "test_data": {}}, state, []))
    assert "PRIOR KNOWLEDGE" in gateway.calls[0][1] and "Double orders" in gateway.calls[0][1]
    assert meta["briefing_items"] == 1


# --- cross-persona clusters ---

def _finding(fid, rule, title, page, personas, severity="medium", category="friction", priority=50.0, detail=""):
    return {"id": fid, "rule": rule, "title": title, "page": page, "personas": personas, "severity": severity,
            "category": category, "priority": priority, "detail": detail, "suggested_fix": f"fix {rule}",
            "evidence": [{"persona": p, "step": 3, "screenshot": None, "url": page} for p in personas]}


RUN = {"id": "r1", "request": {"workspace_id": "default", "decider": "llm"},
       "summary": [{"persona": p, "outcome": o} for p, o in (("a", "completed"), ("b", "abandoned"), ("c", "completed"))]}
REPORT = {"findings": [
    _finding("F-1", "repeated_submit", "'OK' was clicked 2 times and sent 2 POST /orders requests on pay.html",
             "pay.html", ["a"], "high", priority=70),
    _finding("F-2", "no_feedback", "Clicking 'OK' on pay.html gives no visible feedback", "pay.html", ["a", "b"]),
    _finding("F-3", "llm_friction", "Confusing 'OK' on pay.html", "pay.html", ["c"],
             detail="Nothing happened after I pressed it, so I pressed again"),
    _finding("F-4", "small_target", "'Help' is a very small click target on pay.html", "pay.html", ["a"]),
    _finding("F-5", "keyboard_unreachable", "'Coupon' cannot be reached with the Tab key on pay.html", "pay.html",
             ["b"], "high", "accessibility", priority=40),
    _finding("F-6", "axe:color-contrast", "Contrast (pay.html)", "pay.html", ["a"], category="accessibility"),
    _finding("F-7", "axe:color-contrast", "Contrast (cart.html)", "cart.html", ["b"], category="accessibility"),
]}


def test_clusters_consolidate_without_hiding_minority_issues():
    clusters = {tuple(c["key"]): c for c in aggregate.build_clusters(RUN, REPORT)}
    feedback = clusters[("feedback", "pay.html", "ok")]
    assert {m["finding_id"] for m in feedback["members"]} == {"F-1", "F-2", "F-3"}
    assert feedback["frequency"] == {"participants": 3, "of": 3}  # unique participants, not clicks
    assert set(feedback["impacts"]) == {"a", "b", "c"} and feedback["uncertain"]  # F-3 joined by wording
    assert feedback["priority_factors"]["blocking_bonus"] == 10  # b abandoned and was affected
    assert ("target_size",) in clusters and clusters[("target_size",)]["members"][0]["finding_id"] == "F-4"
    keyboard = clusters[("keyboard", "pay.html", "coupon")]
    assert keyboard["priority_score"] >= 70 and keyboard["divergence"] == "only one participant met this"
    assert len(clusters[("axe", "axe:color-contrast")]["members"]) == 2  # same rule, two pages
    assert all(len({m["page"] for m in c["members"]}) == 1 or c["key"][0] in ("axe", "target_size")
               for c in clusters.values())  # nothing merged merely by sharing a page


def test_aggregation_is_idempotent_bounded_and_reviewable(tmp_path):
    from app.store import LocalStore

    store, gateway = LocalStore(tmp_path), FakeGateway()
    first = asyncio.run(aggregate.aggregate(store, RUN, REPORT, gateway))
    assert first["llm_call_count"] == 1 and not first["reused"]
    feedback = next(c for c in first["clusters"] if c["key"][0] == "feedback")
    assert feedback["hypothesis_source"].startswith("LLM inference")
    again = asyncio.run(aggregate.aggregate(store, RUN, REPORT, gateway))
    assert again["reused"] and len(gateway.calls) == 1  # unchanged input: no new call
    changed = {"findings": REPORT["findings"] + [_finding("F-8", "dead_end", "'OK' does not work on pay.html",
                                                          "pay.html", ["c"], "high")]}
    third = asyncio.run(aggregate.aggregate(store, RUN, changed))
    grown = next(c for c in third["clusters"] if c["id"] == feedback["id"])
    assert "F-8" in {m["finding_id"] for m in grown["members"]} and third["runs"] == 2
    assert asyncio.run(aggregate.aggregate(store, RUN, changed))["reused"]


def test_cluster_review_and_jira_export(client):
    alice = signup(client, "j@example.com")
    run = run_now(client, start(client, alice, journey="buy", version="v1", personas=["first_time", "low_vision"]))
    clusters = client.get(f"/api/runs/{run['run_id']}/issue-clusters", headers=alice).json()
    assert clusters["llm_call_count"] == 0 and clusters["clusters"]  # mock runs never call the LLM
    big = next(c for c in clusters["clusters"] if len(c["members"]) > 1)
    member = big["members"][0]["finding_id"]
    assert client.patch(f"/api/issue-clusters/{big['id']}/review", headers=alice,
                        json={"status": "rejected"}).status_code == 422
    reviewed = client.patch(f"/api/issue-clusters/{big['id']}/review", headers=alice, json={
        "status": "accepted", "comment": "one root cause", "title": "Renamed", "remove_findings": [member]}).json()
    assert reviewed["title"] == "Renamed" and member in {m["finding_id"] for m in reviewed["removed_members"]}
    detail = client.get(f"/api/issue-clusters/{big['id']}", headers=alice).json()
    assert detail["review_status"] == "accepted" and detail["findings"]
    assert client.get(f"/api/runs/{run['run_id']}/findings", headers=alice).json()["total_findings"] == \
        run["finding_count"]  # source findings untouched
    rebuilt = client.post(f"/api/runs/{run['run_id']}/aggregate", headers=alice).json()
    assert rebuilt["reused"]
    assert "Common issues across participants" in client.get(f"/api/runs/{run['run_id']}/report", headers=alice).text

    # Jira: owner-only settings, token never returned, only accepted findings, per-ticket results
    assert client.get("/api/integrations/jira", headers=alice).json() == {"configured": False}
    jira = {"base_url": "https://93.184.216.34", "email": "qa@example.com", "project_key": "SHOP",
            "api_token": "secret-api-token-999"}
    saved = client.put("/api/integrations/jira", json=jira, headers=alice).json()
    assert saved["token"].endswith("-999"[-4:]) and "secret" not in json.dumps(saved)
    assert "secret-api-token" not in json.dumps(asyncio.run(client.app.state.store.list_records("integration")))
    assert client.put("/api/integrations/jira", json={**jira, "base_url": "https://127.0.0.1"},
                      headers=alice).status_code in (200, 400)  # private targets are allowed in this test setup
    client.put("/api/integrations/jira", json=jira, headers=alice)
    findings = client.get(f"/api/runs/{run['run_id']}/findings", headers=alice).json()["findings"]
    a, b = findings[0]["id"], findings[1]["id"]
    assert client.post(f"/api/runs/{run['run_id']}/jira", json={"finding_ids": [a]}, headers=alice).status_code == 400
    for fid in (a, b):
        client.patch(f"/api/runs/{run['run_id']}/findings/{fid}/review", json={"status": "accepted"}, headers=alice)
    sent = []

    def jira_api(request):
        sent.append(json.loads(request.content))
        assert request.headers["authorization"].startswith("Basic ")
        if len(sent) == 1:
            return httpx.Response(201, json={"key": "SHOP-1"})
        return httpx.Response(400, json={"errors": {"summary": "too long"}})

    integrations.transport = httpx.MockTransport(jira_api)
    try:
        result = client.post(f"/api/runs/{run['run_id']}/jira", json={"finding_ids": [a, b]}, headers=alice).json()
    finally:
        integrations.transport = None
    assert result["created"] == 1 and result["failed"] == 1 and result["results"][0]["key"] == "SHOP-1"
    assert sent[0]["fields"]["project"] == {"key": "SHOP"} and "Suggested fix" in json.dumps(sent[0])
    log = client.get("/api/audit", headers=alice).json()
    assert any(e["action"] == "export.jira" and "SHOP-1" in e["detail"] for e in log)
    assert "secret-api-token" not in json.dumps(log)


def test_twin_archive_and_generated_drafts(client):
    alice = signup(client, "t@example.com")
    assert client.post("/api/twins/generate", json={"description": "A parent buying school shoes in a hurry"},
                       headers=alice).status_code == 400  # no LLM key
    client.app.state.gateway = FakeGateway()
    draft = client.post("/api/twins/generate", json={"description": "A parent buying school shoes in a hurry"},
                        headers=alice).json()
    assert draft["draft"]["name"] == "Hurried parent" and "review" in draft["status"]
    assert all(t["profile"]["name"] != "Hurried parent" for t in client.get("/api/twins", headers=alice).json())
    client.post("/api/twins/impatient/status", json={"active": False, "reason": "not needed"}, headers=alice)
    assert [t["id"] for t in client.get("/api/twins?status=archived", headers=alice).json()] == ["impatient"]
    refused = client.post("/api/runs", json={"decider": "mock", "twins": ["impatient"]}, headers=alice)
    assert refused.status_code == 400 and "archived" in refused.json()["detail"]
    assert client.get("/api/twins/impatient/versions", headers=alice).json()[0]["version"] == 1  # history kept
    assert client.post("/api/runs", json={"decider": "mock", "personas": ["first_time", "first_time"]},
                       headers=alice).status_code == 400


def test_status_exposes_health_without_secrets(client):
    status = client.get("/api/status").json()
    assert status["store_health"]["ok"] and status["limits"]["feedback_window_ms"] == 1200
    assert status["external_targets"]["private_addresses_allowed"] and status["secret_key_configured"]
    assert "test-secret" not in json.dumps(status)
