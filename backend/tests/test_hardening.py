"""The fixes from docs/analysis/06-improvements.md that are about accounts, data, runs and exports.

Same set-up as test_platform.py: the API in-process, local files, the LLM replaced by test doubles.
"""
import asyncio
import time

from app import knowledge, llm_keys, maintenance, pipeline, security
from app.api import auth
from app.findings import render_html
from app.llm import Gateway
from app.store import LocalStore
from fakes import FakeLLM, ScriptedUser
from test_platform import SHOP, client, run_now, signup, start  # noqa: F401  (client is a fixture)


def login(client, email, password="correct horse", **headers):
    return client.post("/api/auth/login", json={"email": email, "password": password}, headers=headers)


def invite(client, owner, role="member") -> str:
    return client.post("/api/workspaces/current/invites", json={"role": role}, headers=owner).json()["code"]


# --- BUG-01, SEC-02, SEC-04, SEC-05, SCL-02: accounts ---

def test_a_removed_member_can_sign_in_and_start_again(client):
    alice = signup(client, "owner1@example.com", "Owner")
    bob = signup(client, "bob1@example.com", "Bob", invite_code=invite(client, alice))
    bob_id = next(m["user_id"] for m in client.get("/api/workspaces/current", headers=alice).json()["members"]
                  if m["name"] == "Bob")
    assert client.delete(f"/api/workspaces/current/members/{bob_id}", headers=alice).status_code == 204

    me = client.get("/api/auth/me", headers=bob | {"X-Workspace": "default"})  # a stale workspace header is ignored
    assert me.status_code == 200 and me.json()["workspace_id"] is None and me.json()["workspaces"] == []
    assert client.get("/api/projects", headers=bob).status_code == 403
    assert login(client, "bob1@example.com").status_code == 200

    joined = client.post("/api/workspaces/join", json={"code": invite(client, alice, "viewer")}, headers=bob)
    assert joined.status_code == 200 and joined.json()["role"] == "viewer"
    assert client.get("/api/projects", headers=bob).status_code == 200
    # or, with no invitation, a workspace of their own
    carol = signup(client, "carol1@example.com", "Carol", invite_code=invite(client, alice))
    carol_id = next(m["user_id"] for m in client.get("/api/workspaces/current", headers=alice).json()["members"]
                    if m["name"] == "Carol")
    client.delete(f"/api/workspaces/current/members/{carol_id}", headers=alice)
    own = client.post("/api/workspaces", json={"name": "Carol's"}, headers=carol)
    assert own.status_code == 201 and client.get("/api/projects", headers=carol).status_code == 200


def test_the_invitation_code_travels_in_the_body_not_the_url(client):
    alice = signup(client, "owner2@example.com")
    bob = signup(client, "bob2@example.com")
    code = invite(client, alice)
    assert client.post(f"/api/workspaces/join?code={code}", headers=bob).status_code == 422
    assert client.post("/api/workspaces/join", json={"code": code}, headers=bob).status_code == 200
    assert client.post("/api/workspaces/join", json={"code": code}, headers=bob).status_code == 400  # used


def test_sign_up_is_open_only_until_the_first_account(client, monkeypatch):
    monkeypatch.setenv("ALLOW_SIGNUP", "")
    body = {"password": "correct horse", "name": "N"}
    assert client.get("/api/status").json()["auth"]["signup"] is True
    alice = signup(client, "first@example.com")
    assert client.get("/api/status").json()["auth"]["signup"] is False
    assert client.post("/api/auth/register", json={**body, "email": "late@example.com"}).status_code == 403
    signup(client, "invited@example.com", invite_code=invite(client, alice))  # an invitation still works
    monkeypatch.setenv("ALLOW_SIGNUP", "1")
    assert client.post("/api/auth/register", json={**body, "email": "open@example.com"}).status_code == 201
    monkeypatch.setenv("ALLOW_SIGNUP", "0")
    assert client.post("/api/auth/register", json={**body, "email": "shut@example.com"}).status_code == 403


def test_a_setup_code_claims_a_new_server(client, monkeypatch):
    monkeypatch.setenv("ALLOW_SIGNUP", "")
    monkeypatch.setenv("BOOTSTRAP_CODE", "open-sesame")
    body = {"email": "owner3@example.com", "password": "correct horse", "name": "Owner"}
    assert client.post("/api/auth/register", json=body).status_code == 403
    assert client.post("/api/auth/register", json={**body, "invite_code": "guess"}).status_code == 403
    ok = client.post("/api/auth/register", json={**body, "invite_code": "open-sesame"})
    assert ok.status_code == 201
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {ok.json()['token']}"}).json()
    assert me["workspace_id"] == "default" and me["role"] == "owner"


def test_server_keys_are_used_only_by_the_workspaces_the_operator_allows(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "server-key-0123456789")
    alice = signup(client, "operator@example.com")  # the default workspace
    bob = signup(client, "tenant@example.com")
    store, gateway = client.app.state.store, Gateway.from_config()
    bob_ws = client.get("/api/auth/me", headers=bob).json()["workspace_id"]

    def can_decide(workspace):
        return bool(asyncio.run(llm_keys.gateway_for(store, gateway, workspace)).available("decide"))

    assert can_decide("default") and not can_decide(bob_ws)
    client.app.state.gateway = gateway
    shown = lambda who: [k["source"] for p in client.get("/api/llm", headers=who).json()["providers"]  # noqa: E731
                         for k in p["keys"]]
    assert "server" in shown(alice) and "server" not in shown(bob)
    monkeypatch.setenv("SERVER_KEY_WORKSPACES", "*")
    assert can_decide(bob_ws) and "server" in shown(bob)
    monkeypatch.setenv("SERVER_KEY_WORKSPACES", f"{bob_ws}")
    assert can_decide(bob_ws) and not can_decide("default")
    refused = client.post("/api/runs", json={"personas": ["first_time"]}, headers=alice)
    assert refused.status_code == 400 and "API key" in refused.json()["detail"]


def test_a_password_change_ends_the_other_sessions_and_logout_deletes_the_session(client):
    alice = signup(client, "pw@example.com")
    other = {"Authorization": "Bearer " + login(client, "pw@example.com").json()["token"]}
    assert client.get("/api/auth/me", headers=other).status_code == 200
    changed = client.patch("/api/auth/me", json={"new_password": "brand new pass", "current_password": "correct horse"},
                           headers=alice)
    assert changed.status_code == 200
    assert client.get("/api/auth/me", headers=other).status_code == 401  # signed out by the change
    assert client.get("/api/auth/me", headers=alice).status_code == 200  # the one that asked stays
    assert login(client, "pw@example.com", "brand new pass").status_code == 200
    store = client.app.state.store
    token_id = security.token_id(alice["Authorization"].split()[1])
    assert asyncio.run(store.get_record("session", token_id)) is not None
    client.post("/api/auth/logout", headers=alice)
    assert asyncio.run(store.get_record("session", token_id)) is None  # gone, not just expired


def test_failed_sign_ins_are_limited_per_address_so_nobody_can_lock_another_person_out(client, monkeypatch):
    monkeypatch.setenv("TRUST_PROXY", "1")
    signup(client, "victim@example.com")
    attacker, friend = {"X-Forwarded-For": "203.0.113.9"}, {"X-Forwarded-For": "198.51.100.4"}
    for _ in range(5):
        assert login(client, "victim@example.com", "wrong", **attacker).status_code == 401
    blocked = login(client, "victim@example.com", "correct horse", **attacker)  # even the right password: blocked
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0
    assert login(client, "victim@example.com", **friend).status_code == 200  # the real owner, elsewhere, is fine
    assert login(client, "nobody@example.com", "wrong", **friend).status_code == 401  # unknown: same answer
    store = client.app.state.store
    assert asyncio.run(store.list_records("throttle"))  # kept in the store, so it survives a restart
    assert "victim@example.com" not in str(asyncio.run(store.list_records("throttle")))  # and is not readable


def test_sign_up_is_rate_limited_per_address(client, monkeypatch):
    monkeypatch.setenv("TRUST_PROXY", "1")
    attacker = {"X-Forwarded-For": "203.0.113.50"}
    for n in range(auth.SIGNUP_PER_HOUR):
        r = client.post("/api/auth/register", json={"email": f"bulk{n}@example.com", "password": "correct horse",
                                                    "name": "B"}, headers=attacker)
        assert r.status_code == 201
    extra = client.post("/api/auth/register", json={"email": "bulk-x@example.com", "password": "correct horse",
                                                    "name": "B"}, headers=attacker)
    assert extra.status_code == 429


def test_records_that_must_be_unique_or_current_cannot_be_written_twice(client):
    store = client.app.state.store
    alice = signup(client, "race@example.com")
    code = invite(client, alice)

    async def two_creates():
        record = {"id": "same", "created_at": 1}
        return await asyncio.gather(store.create_record("email", dict(record)), store.create_record("email", dict(record)))

    assert sorted(asyncio.run(two_creates())) == [False, True]

    async def two_people_use_one_invitation():
        return await asyncio.gather(auth._take_invite(store, code), auth._take_invite(store, code),
                                    return_exceptions=True)

    used = asyncio.run(two_people_use_one_invitation())
    assert sum(isinstance(r, tuple) for r in used) == 1 and sum(isinstance(r, Exception) for r in used) == 1

    async def five_edits_at_once():  # each reads, changes and saves the workspace: none may be lost
        await asyncio.gather(*(auth.update_workspace(store, "default", lambda w, i=i: {
            **w, "invites": [*w.get("invites", []), {"id": f"extra{i}", "role": "member", "expires_at": 9e12,
                                                      "created_by": "t"}]}) for i in range(5)))
        return await store.get_record("workspace", "default")

    ids = {i["id"] for i in asyncio.run(five_edits_at_once())["invites"]}
    assert {f"extra{i}" for i in range(5)} <= ids


def test_the_local_store_filters_by_workspace_and_by_contained_fields(tmp_path):
    store = LocalStore(tmp_path)

    async def go():
        await store.save_record("thing", {"id": "a", "created_at": 1, "workspace_id": "w1", "tags": [{"k": "x"}]})
        await store.save_record("thing", {"id": "b", "created_at": 2, "tags": []})  # no workspace: "default"
        await store.save_record("thing", {"id": "c", "created_at": 3, "workspace_id": "w1", "n": 3})
        return (await store.list_records("thing", workspace_id="w1"), await store.list_records("thing", workspace_id="default"),
                await store.list_records("thing", contains={"tags": [{"k": "x"}]}), await store.list_records("thing", latest=2),
                await store.replace_record("thing", {"id": "c", "created_at": 3, "n": 4}, 0),
                await store.replace_record("thing", {"id": "c", "created_at": 3, "n": 5}, 0),
                await store.get_record("thing", "c"))

    w1, default, tagged, newest, first_write, stale_write, current = asyncio.run(go())
    assert [r["id"] for r in w1] == ["a", "c"] and [r["id"] for r in default] == ["b"]
    assert [r["id"] for r in tagged] == ["a"] and [r["id"] for r in newest] == ["b", "c"]
    assert first_write is True and stale_write is False and current["n"] == 4 and current["rev"] == 1


# --- BUG-02: what a run may say about a known issue ---

ISSUE = {"id": "kn_1", "workspace_id": "default", "project_id": "prj_1", "item_type": "known_issue", "status": "open",
         "title": "Register error", "content": "c", "finding_key": "register-error", "journey_id": "register",
         "application_id": None, "page": "register.html", "created_at": 1, "updated_at": 1, "evidence": [],
         "absent_in": [], "revisions": [], "source_type": "human", "app_version": "v1"}


def link(store, *, journey="register", reached="register.html", findings=(), outcome="completed", run_id="r1",
         warnings=()):
    run = {"id": run_id, "created_at": 10, "request": {"workspace_id": "default", "project_id": "prj_1",
                                                      "journey": journey, "version": "v2", "application_id": None}}
    report = {"findings": [{"key": k, "id": "F-001"} for k in findings], "warnings": list(warnings)}
    results = [{"outcome": outcome, "events": [{"url": f"http://h/shop/v2/{reached}", "step": 1}]}]

    async def go():
        await knowledge.link_findings(store, run, report, results)
        return (await store.get_record("knowledge", "kn_1"))["absent_in"]

    return asyncio.run(go())


def test_absence_counts_only_for_the_same_journey_and_a_page_that_was_reached(tmp_path):
    store = LocalStore(tmp_path)
    asyncio.run(store.save_record("knowledge", dict(ISSUE)))
    assert link(store, journey="buy") == []  # a different journey says nothing about a sign-up problem
    assert link(store, reached="index.html") == []  # nobody reached the page the issue is on
    assert link(store, outcome="error") == []  # a session that broke shows nothing
    assert link(store, warnings=["a session could not be analysed"]) == []
    seen = link(store)
    assert [a["run_id"] for a in seen] == ["r1"]
    assert [a["run_id"] for a in link(store)] == ["r1"]  # analysing the same run again replaces, never repeats
    assert link(store, findings=["register-error"]) == []  # and if it is found this time, the old entry goes
    kept = asyncio.run(store.get_record("knowledge", "kn_1"))
    assert [e["run_id"] for e in kept["evidence"]] == ["r1"] and kept["evidence"][0]["auto"]
    assert [e["run_id"] for e in asyncio.run(_after_second_pass(store))["evidence"]] == ["r1"]  # not doubled


async def _after_second_pass(store):
    return await store.get_record("knowledge", "kn_1")


# --- BUG-03, BUG-04: cancelling, time limit, failing participants ---

class SlowAnalysis(FakeLLM):
    async def complete(self, role, *args, **kwargs):
        if role == "analyse":
            await asyncio.sleep(60)
        return await super().complete(role, *args, **kwargs)


def execute(client, run_id, gateway, during=None):
    store = client.app.state.store

    async def go():
        run = await store.claim_run("test")
        task = asyncio.create_task(pipeline.execute_run(store, run, gateway, f"{SHOP}/{run['request']['version']}"))
        if during:
            await during(store)
        await task
        return await store.get_run(run_id)

    return asyncio.run(go())


def test_cancelling_during_the_analysis_stops_it(client, monkeypatch):
    monkeypatch.setattr(pipeline, "CANCEL_POLL_S", 0.2)
    alice = signup(client, "cancel@example.com")
    run_id = start(client, alice, journey="register", version="v1", personas=["first_time"])

    async def cancel_when_analysing(store):
        for _ in range(600):
            if (await store.get_run(run_id))["status"] == "analyzing":
                break
            await asyncio.sleep(0.1)
        assert client.post(f"/api/runs/{run_id}/cancel", headers=alice).status_code == 200

    run = execute(client, run_id, SlowAnalysis(), cancel_when_analysing)
    assert run["status"] == "cancelled" and run["finished_at"]
    assert asyncio.run(client.app.state.store.get_report(run_id)) is None
    assert asyncio.run(client.app.state.store.get_persona_runs(run_id))[0]["events"]  # the evidence is kept


class SlowUser(ScriptedUser):
    async def decide(self, *args, **kwargs):
        await asyncio.sleep(2)
        return await super().decide(*args, **kwargs)


def test_the_time_limit_keeps_and_analyses_what_was_recorded(client, monkeypatch):
    monkeypatch.setenv("RUN_TIMEOUT_S", "7")
    monkeypatch.setattr("app.pipeline.LLMDecider", lambda gateway: SlowUser())
    alice = signup(client, "limit@example.com")
    run = run_now(client, start(client, alice, journey="buy", version="v1", personas=["first_time"]))
    assert run["status"] == "done", run["error"]
    session = run["summary"][0]
    assert session["outcome"] == "error" and "time limit" in session["reason"]
    report = client.get(f"/api/runs/{run['run_id']}/findings", headers=alice).json()
    assert "time limit" in report["partial"] and report["warnings"][0] == report["partial"]
    assert report["total_findings"] >= 1  # written from the steps that were recorded
    assert "Incomplete" in client.get(f"/api/runs/{run['run_id']}/report", headers=alice).text


def test_one_participant_failing_does_not_fail_the_run(client, monkeypatch):
    real = pipeline.run_persona

    async def flaky(browser, persona, *args, **kwargs):
        if persona["id"] == "low_vision":
            raise OSError("storage is down")
        return await real(browser, persona, *args, **kwargs)

    monkeypatch.setattr(pipeline, "run_persona", flaky)
    alice = signup(client, "isolate@example.com")
    run = run_now(client, start(client, alice, journey="register", version="v1", personas=["first_time", "low_vision"]))
    assert run["status"] == "done", run["error"]
    outcomes = {s["persona"]: s for s in run["summary"]}
    assert outcomes["first_time"]["outcome"] == "completed"
    assert outcomes["low_vision"]["outcome"] == "error" and "storage is down" in outcomes["low_vision"]["reason"]


def test_a_missing_screenshot_does_not_end_the_session(client):
    from playwright.async_api import Page

    calls = {"n": 0}
    real = Page.screenshot

    async def flaky(self, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("Page.screenshot: Timeout 30000ms exceeded")
        return await real(self, *args, **kwargs)

    Page.screenshot = flaky
    try:
        alice = signup(client, "shot@example.com")
        run = run_now(client, start(client, alice, journey="register", version="v1", personas=["first_time"]))
    finally:
        Page.screenshot = real
    assert run["status"] == "done" and run["summary"][0]["outcome"] != "error", run


# --- BUG-05, BUG-06, SEC-06: exports ---

def test_reports_link_to_the_replay_and_the_pdf_carries_screenshots(client):
    alice = signup(client, "report@example.com")
    run = run_now(client, start(client, alice, journey="buy", version="v1", personas=["first_time"]))
    rid = run["run_id"]
    with_origin = client.get(f"/api/runs/{rid}/report", headers=alice | {"Origin": "https://app.example.com"}).text
    assert f"(https://app.example.com/runs/{rid}/replay?persona=first_time&step=" in with_origin
    assert "/screenshots/" not in with_origin and "![" not in with_origin
    assert "open run" in client.get(f"/api/runs/{rid}/report", headers=alice).text  # no address to link to
    pdf = client.get(f"/api/runs/{rid}/report.pdf", headers=alice)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and len(pdf.content) > 20_000
    page = render_html("# T\n\n![Evidence, p step 1](shot:p/s.jpg)\n", {"p/s.jpg": "data:image/jpeg;base64,AAAA"})
    assert '<img src="data:image/jpeg;base64,AAAA"' in page
    assert "<img" not in render_html("![x](shot:p/s.jpg)\n", {})
    link = render_html("- see [first step](https://app.example.com/runs/r?a=1&b=2)\n")
    assert '<a href="https://app.example.com/runs/r?a=1&amp;b=2">first step</a>' in link


def test_the_reviewer_name_cannot_be_chosen_by_the_client(client):
    alice = signup(client, "review@example.com", "Real Name")
    run = run_now(client, start(client, alice, journey="register", version="v1", personas=["first_time"]))
    fid = client.get(f"/api/runs/{run['run_id']}/findings", headers=alice).json()["findings"][0]["id"]
    saved = client.patch(f"/api/runs/{run['run_id']}/findings/{fid}/review", headers=alice,
                         json={"status": "accepted", "reviewer": "Somebody Else"}).json()
    assert saved["reviewer"] == "Real Name"


def test_a_viewer_cannot_make_the_server_build_clusters(client):
    alice = signup(client, "owner4@example.com")
    viewer = signup(client, "viewer4@example.com", invite_code=invite(client, alice, "viewer"))
    member = signup(client, "member4@example.com", invite_code=invite(client, alice, "member"))
    run = run_now(client, start(client, alice, journey="buy", version="v1", personas=["first_time", "low_vision"]))
    rid = run["run_id"]
    asyncio.run(client.app.state.store.delete_record("aggregation", rid))  # as for a run from before clusters existed
    assert client.get(f"/api/runs/{rid}/issue-clusters", headers=viewer).status_code == 409
    assert asyncio.run(client.app.state.store.get_record("aggregation", rid)) is None
    assert client.get(f"/api/runs/{rid}/issue-clusters", headers=member).status_code == 200


# --- BUG-07 .. BUG-12 ---

def test_analytics_offers_the_versions_that_exist_and_cancelled_runs_are_not_failed(client):
    alice = signup(client, "stats@example.com")
    run_now(client, start(client, alice, journey="register", version="v1", personas=["first_time"]))
    assert client.get("/api/analytics", headers=alice).json()["versions"] == ["v1"]
    queued = start(client, alice, journey="register", version="v1", personas=["first_time"])
    client.post(f"/api/runs/{queued}/cancel", headers=alice)
    labels = [a["label"] for a in client.get("/api/dashboard", headers=alice).json()["activity"]]
    assert any(label.startswith("Run cancelled:") for label in labels)
    assert not any(label.startswith("Run failed:") for label in labels)


def test_the_expected_size_of_a_journey_reaches_the_analysis():
    from app.findings import engine

    result = {"persona": "p", "outcome": "completed", "events": [
        {"step": 1, "url": "http://h/a.html", "action": "click"}, {"step": 2, "url": "http://h/b.html", "action": "click"},
        {"step": 3, "url": "http://h/c.html", "action": "click"}]}
    journey = {"name": "J", "goal": "G", "expected_max_pages": 2, "direct_path": []}
    text = engine.evidence_text(result, {}, journey, [], [])
    assert "EXPECTED SIZE: the journey should need at most 2 pages; this participant visited 3" in text
    assert "EXPECTED SIZE" not in engine.evidence_text(result, {}, {**journey, "expected_max_pages": None}, [], [])


def test_the_demo_order_endpoint_survives_bad_input(client):
    headers = {"X-PP-Session": "s1", "Content-Type": "application/json"}
    for body in (b'{"delay_ms": "slow"}', b'{"delay_ms": null}', b'{"delay_ms": 1e999}', b'{"delay_ms": [1]}',
                 b'{"delay_ms": -5, "items": "x"}'):
        r = client.post("/demo-api/orders", content=body, headers=headers)
        assert r.status_code == 200 and "order_id" in r.json(), body
    assert client.post("/demo-api/orders", content=b"not json", headers={"X-PP-Session": "s1"}).status_code == 200


def test_environment_ids_are_generated_and_other_hosts_are_listed(client):
    alice = signup(client, "envs@example.com")
    made = client.post("/api/applications", headers=alice, json={"name": "A", "environments": [
        {"name": "qa 1", "base_url": f"{SHOP}/v1", "allowed_hosts": ["Login.Example.com", "login.example.com"]},
        {"name": "qa-1", "base_url": f"{SHOP}/v2"}, {"name": "a/b", "base_url": f"{SHOP}/v1"}]}).json()
    ids = [e["id"] for e in made["environments"]]
    assert len(set(ids)) == 3 and all(i.startswith("env_") for i in ids)
    assert made["environments"][0]["allowed_hosts"] == ["login.example.com"]
    odd = made["environments"][2]["id"]
    assert client.post(f"/api/applications/{made['id']}/environments/{odd}/check", headers=alice).status_code == 200
    edited = client.patch(f"/api/applications/{made['id']}", headers=alice, json={"environments": [
        {"name": "QA 1", "base_url": f"{SHOP}/v1"}, {"name": "brand new", "base_url": f"{SHOP}/v1"}]}).json()
    assert edited["environments"][0]["id"] == ids[0]  # same name: same id, so earlier runs still point at it
    assert edited["environments"][1]["id"] not in ids
    assert client.post("/api/applications", headers=alice, json={"name": "B", "environments": [
        {"name": "x", "base_url": f"{SHOP}/v1", "allowed_hosts": ["bad host!"]}]}).status_code == 422


def test_twin_ids_chosen_by_the_client_belong_to_their_workspace(client):
    alice, bob = signup(client, "ta@example.com"), signup(client, "tb@example.com")
    profile = client.get("/api/twins/first_time", headers=alice).json()["profile"]
    a = client.post("/api/twins", json={"id": "mine", "profile": profile}, headers=alice)
    b = client.post("/api/twins", json={"id": "mine", "profile": profile}, headers=bob)
    assert a.status_code == b.status_code == 201 and a.json()["id"] != b.json()["id"]
    assert client.post("/api/twins", json={"id": "mine", "profile": profile}, headers=alice).status_code == 409
    bob_ws = client.get("/api/auth/me", headers=bob).json()["workspace_id"]
    squat = client.post("/api/twins", json={"id": f"{bob_ws}_first_time", "profile": profile}, headers=alice)
    assert squat.status_code == 201
    assert "first_time" in client.get("/api/twins", headers=bob).json()[0]["id"] or len(client.get("/api/twins", headers=bob).json()) >= 3


# --- ENG-02, ENG-04, SCL-04, SCL-06 ---

def test_housekeeping_removes_expired_records_and_old_runs(client, monkeypatch):
    store, now = client.app.state.store, time.time()

    async def seed():
        await store.save_record("session", {"id": "s_old", "user_id": "u", "created_at": 1, "expires_at": now - 10})
        await store.save_record("session", {"id": "s_new", "user_id": "u", "created_at": 1, "expires_at": now + 1000})
        await store.save_record("throttle", {"id": "t_old", "created_at": 1, "hits": [], "expires_at": now - 1})
        await store.save_record("invite_used", {"id": "i_old", "created_at": 1, "expires_at": now - 1})
        await store.create_run({"id": "old-run", "status": "done", "request": {"journey": "buy", "version": "v1"},
                                "summary": [], "created_at": now - 10 * 86400, "finding_count": 0})
        await store.create_run({"id": "stuck-run", "status": "running", "request": {"journey": "buy", "version": "v1"},
                                "summary": [], "created_at": now - 10 * 86400, "finding_count": 0})

    asyncio.run(seed())
    removed = asyncio.run(maintenance.sweep(store))
    assert removed == {"session": 1, "throttle": 1, "invite_used": 1}  # retention is off by default
    assert asyncio.run(store.get_record("session", "s_new")) and asyncio.run(store.get_run("old-run"))
    monkeypatch.setenv("RETENTION_DAYS", "5")
    assert asyncio.run(maintenance.sweep(store)) == {"run": 1}
    assert asyncio.run(store.get_run("old-run")) is None and asyncio.run(store.get_run("stuck-run"))  # not while active


def test_runs_projects_workspaces_and_accounts_can_be_deleted(client):
    alice = signup(client, "del-owner@example.com", "Owner")
    member = signup(client, "del-member@example.com", invite_code=invite(client, alice))
    run = run_now(client, start(client, alice, journey="register", version="v1", personas=["first_time"]))
    rid = run["run_id"]
    assert client.delete(f"/api/runs/{rid}", headers=member).status_code == 403  # owners only
    assert client.delete(f"/api/runs/{rid}", headers=alice).status_code == 204
    assert client.get(f"/api/runs/{rid}", headers=alice).status_code == 404
    store = client.app.state.store
    assert asyncio.run(store.get_report(rid)) is None and asyncio.run(store.get_persona_runs(rid)) == []

    project = client.post("/api/projects", json={"name": "P"}, headers=alice).json()["id"]
    in_project = start(client, alice, journey="register", version="v1", personas=["first_time"], project_id=project)
    assert client.delete(f"/api/projects/{project}", headers=alice).status_code == 409  # it has a run
    asyncio.run(store.update_run(in_project, status="done"))
    assert client.delete(f"/api/projects/{project}?delete_runs=true", headers=alice).status_code == 204
    assert client.get(f"/api/runs/{in_project}", headers=alice).status_code == 404
    assert client.get(f"/api/projects/{project}", headers=alice).status_code == 404

    # an account: needs the password, and a shared workspace must keep an owner
    assert client.request("DELETE", "/api/auth/me", json={"current_password": "wrong"}, headers=member).status_code == 400
    assert client.request("DELETE", "/api/auth/me", json={"current_password": "correct horse"},
                          headers=alice).status_code == 409  # the only owner of a workspace with a member
    assert client.request("DELETE", "/api/auth/me", json={"current_password": "correct horse"},
                          headers=member).status_code == 204
    assert login(client, "del-member@example.com").status_code == 401
    assert client.post("/api/auth/register", json={"email": "del-member@example.com", "password": "correct horse",
                                                   "name": "again"}).status_code == 201  # the address is free again

    solo = signup(client, "solo@example.com")
    solo_ws = client.get("/api/auth/me", headers=solo).json()["workspace_id"]
    client.post("/api/projects", json={"name": "Mine"}, headers=solo)
    assert client.request("DELETE", "/api/workspaces/current?confirm=nope", headers=solo).status_code == 400
    name = client.get("/api/workspaces/current", headers=solo).json()["name"]
    assert client.request("DELETE", f"/api/workspaces/current?confirm={name}", headers=solo).status_code == 204
    assert asyncio.run(store.get_record("workspace", solo_ws)) is None
    assert asyncio.run(store.list_records("project", workspace_id=solo_ws)) == []


def test_run_limits_are_per_workspace(client, monkeypatch):
    monkeypatch.setenv("MAX_RUNS_PER_DAY", "2")
    alice, bob = signup(client, "lim-a@example.com"), signup(client, "lim-b@example.com")
    body = {"journey": "register", "version": "v1", "personas": ["first_time"]}
    assert client.post("/api/runs", json=body, headers=alice).status_code == 202
    assert client.post("/api/runs", json=body, headers=alice).status_code == 202
    refused = client.post("/api/runs", json=body, headers=alice)
    assert refused.status_code == 429  # three runs waiting, and over the daily limit
    assert client.post("/api/runs", json=body, headers=bob).status_code == 202  # another workspace is not affected


def test_reanalysis_is_a_background_job_with_a_status(client):
    alice = signup(client, "again@example.com")
    run = run_now(client, start(client, alice, journey="register", version="v1", personas=["first_time"]))
    rid = run["run_id"]
    assert client.get(f"/api/runs/{rid}/reanalysis", headers=alice).json()["status"] == "idle"
    started = client.post(f"/api/runs/{rid}/reanalyse", headers=alice)
    assert started.status_code == 202 and started.json()["status"] == "running"
    for _ in range(100):
        state = client.get(f"/api/runs/{rid}/reanalysis", headers=alice).json()
        if state["status"] != "running":
            break
        time.sleep(0.2)
    assert state["status"] == "done" and state["total_findings"] >= 1, state
    fid = client.get(f"/api/runs/{rid}/findings", headers=alice).json()["findings"][0]["id"]
    client.patch(f"/api/runs/{rid}/findings/{fid}/review", json={"status": "accepted"}, headers=alice)
    assert client.post(f"/api/runs/{rid}/reanalyse", headers=alice).status_code == 409  # reviews would be detached


def test_headers_hidden_api_pages_and_operator_metrics(client):
    health = client.get("/healthz")
    assert health.headers["x-content-type-options"] == "nosniff" and health.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in health.headers["content-security-policy"]
    assert client.get("/openapi.json").status_code == 404 and client.get("/docs").status_code == 404
    operator = signup(client, "ops@example.com")
    tenant = signup(client, "tenant2@example.com")
    assert client.get("/api/metrics", headers=tenant).status_code == 403
    data = client.get("/api/metrics", headers=operator).json()
    assert data["requests_total"] > 0 and set(data["runs"]) >= {"queued", "running", "done", "failed"}
    text = client.get("/api/metrics?format=prometheus", headers=operator).text
    assert "personapilot_requests_total" in text and 'personapilot_runs{status="queued"}' in text


def test_status_reports_an_incomplete_database(client, monkeypatch):
    from app.api import routes

    async def missing():
        return ["runs.cancel_requested is missing: run migration 005_cancel_requested.sql"]

    monkeypatch.setattr(client.app.state.store, "schema_problems", missing, raising=False)
    monkeypatch.setitem(routes._schema_seen, "at", 0.0)
    health = client.get("/api/status").json()["store_health"]
    assert health["ok"] is False and "005" in health["missing"][0]
    monkeypatch.setitem(routes._schema_seen, "at", 0.0)
