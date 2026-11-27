"""Fill an empty store with demo data for every screen, by driving the real API in process.

Usage (from backend/, with the API server STOPPED so its worker does not take the seed's runs):
  python seed.py                     # mock decisions: no LLM quota, real browser and screenshots
  python seed.py --decider llm       # real LLM (about 46 decisions per 3-twin run, four runs)
  python seed.py --local             # local files in runs/, even if .env names a Supabase project

Writes to the store named in .env (Supabase when SUPABASE_URL and SUPABASE_KEY are set). It refuses to
run twice. To start again on Supabase, this DELETES EVERY ROW (screenshots stay in the bucket):
  truncate runs, persona_runs, steps, reports, reviews, digital_twins, twin_versions,
           behaviour_observations, twin_metrics, twin_proposals, records cascade;
Demo data only: do not run it against a project that holds real work.
"""
import argparse
import asyncio
import os
import secrets
import sys
import time

import httpx

from app import config
from run_agent import serve_shop

OWNER, MEMBER, VIEWER = "owner@example.com", "tester@example.com", "viewer@example.com"
TWINS = ["first_time", "low_vision", "impatient"]
LOCAL_SHOP = "http://127.0.0.1:8000/shop"  # where `uvicorn app.main:app --port 8000` serves the demo shop


class Api:
    """The application's own endpoints, signed in as one user. Any error stops the seed."""

    def __init__(self, client: httpx.AsyncClient):
        self.client, self.headers = client, {}

    async def call(self, method: str, path: str, **kwargs):
        resp = await self.client.request(method, path, headers=self.headers, **kwargs)
        if resp.status_code >= 300:
            raise SystemExit(f"{method} {path} failed: HTTP {resp.status_code} {resp.text[:300]}")
        return resp.json() if resp.content else None

    async def get(self, path, **params):
        return await self.call("GET", path, params=params or None)

    async def post(self, path, body=None):
        return await self.call("POST", path, json=body)

    async def patch(self, path, body):
        return await self.call("PATCH", path, json=body)


async def register(api: Api, email: str, name: str, password: str, **extra) -> dict:
    return await api.post("/api/auth/register", {"email": email, "name": name, "password": password, **extra})


async def run_now(api: Api, app, shop: str, label: str, **body) -> dict:
    """Queue a run and execute it here, as the worker would."""
    from app.pipeline import execute_run

    run_id = (await api.post("/api/runs", body))["run_id"]
    print(f"  {label}: {run_id} ...", flush=True)
    store, started = app.state.store, time.time()
    while True:
        claimed = await store.claim_run("seed")
        if claimed:
            await execute_run(store, claimed, app.state.gateway, f"{shop}/{claimed['request']['version']}")
        run = await api.get(f"/api/runs/{run_id}")
        if run["status"] in ("done", "failed", "cancelled"):
            break
        if time.time() - started > 1800:
            raise SystemExit(f"run {run_id} did not finish; is another server using this store?")
        await asyncio.sleep(3)
    if run["status"] != "done":
        raise SystemExit(f"run {run_id} {run['status']}: {run['error']}")
    print(f"      done in {time.time() - started:.0f}s, {run['finding_count']} findings")
    return run


async def findings_of(api: Api, run_id: str) -> list[dict]:
    return (await api.get(f"/api/runs/{run_id}/findings"))["findings"]


async def review(api: Api, run_id: str, finding_id: str, status: str, comment: str):
    await api.patch(f"/api/runs/{run_id}/findings/{finding_id}/review", {"status": status, "comment": comment})


async def validate_observations(api: Api, twin_ids: list[str], run_id: str) -> int:
    """Accept this run's observations, but reject one so both outcomes can be seen."""
    count, rejected = 0, False
    for twin in twin_ids:
        for o in await api.get(f"/api/twins/{twin}/history", run_id=run_id, status="pending"):
            decision = "accepted" if rejected else "rejected"
            rejected = True
            await api.post(f"/api/twins/{twin}/observations/{o['id']}/validate",
                           {"decision": decision, "reason": "Seed: checked against the replay."})
            count += 1
    return count


async def seed(api: Api, app, shop: str, decider: str, password: str):
    print("Accounts and workspace")
    owner = await register(api, OWNER, "Olivia Owner", password, workspace_name="PersonaPilot Demo")
    workspace = owner["workspaces"][0]["id"]
    owner_headers = {"Authorization": f"Bearer {owner['token']}", "X-Workspace": workspace}
    api.headers = owner_headers
    for email, name, role in ((MEMBER, "Manoj Member", "member"), (VIEWER, "Vera Viewer", "viewer")):
        code = (await api.post("/api/workspaces/current/invites", {"role": role}))["code"]
        api.headers = {}
        await register(api, email, name, password, invite_code=code)
        api.headers = owner_headers

    print("Projects, application, journey")
    project = (await api.post("/api/projects", {
        "name": "Demo Shop Checkout", "client_label": "Demo client",
        "description": "Compare checkout on shop v1 (planted issues) and v2 (fixed)."}))["id"]
    old = (await api.post("/api/projects", {"name": "Old Landing Page", "description": "Archived example."}))["id"]
    await api.patch(f"/api/projects/{old}", {"archived": True})
    application = (await api.post("/api/applications", {
        "name": "Demo Shop (local)", "project_id": project,
        "description": "The bundled shop, registered like an external app. Runs need ALLOW_PRIVATE_TARGETS=1.",
        "environments": [{"name": "Local v1", "base_url": f"{LOCAL_SHOP}/v1"},
                         {"name": "Local v2", "base_url": f"{LOCAL_SHOP}/v2"}]}))["id"]
    journey = {"name": "Add a product to the bag", "application_id": application,
               "goal": "Open a product and add it to the bag.", "start_path": "index.html",
               "success": {"url_contains": "cart.html"}, "max_steps": 15, "reference_actions": 3,
               "direct_path": ["index.html", "product.html", "cart.html"]}
    journey_id = (await api.post("/api/journeys", journey))["id"]
    await api.patch(f"/api/journeys/{journey_id}", {**journey, "max_steps": 20, "expected_version": 1,
                                                    "change_reason": "Allow slower participants."})

    print("Digital twins")
    twins = {t["id"] for t in await api.get("/api/twins")}
    ids = [t if t in twins else f"{workspace}_{t}" for t in TWINS]
    profile = {"name": "Keyboard Professional", "description": "Works fast without a mouse.",
               "experience_level": "expert", "goals": {"primary": "Finish the task using only the keyboard"},
               "abilities": {"technical_literacy": "high", "interaction": ["keyboard"],
                             "accessibility_needs": ["visible focus"]},
               "browser": {"keyboard_only": True}}
    custom = await api.post("/api/twins", {"profile": profile})
    await api.patch(f"/api/twins/{custom['id']}", {
        "profile": {**profile, "tendencies": {"patience": 35}}, "expected_version": 1,
        "change_reason": "Interviews suggest less patience."})
    retired = await api.post("/api/twins", {"profile": {**profile, "name": "Retired Tester"}})
    await api.post(f"/api/twins/{retired['id']}/status", {"active": False, "reason": "No longer used."})

    print("Runs (each opens a real browser)")
    common = {"journey": "buy", "twins": ids, "project_id": project, "decider": decider}
    first = await run_now(api, app, shop, "1/4 checkout v1", version="v1", **common)

    found = await findings_of(api, first["run_id"])
    if not found:
        raise SystemExit("the first run produced no findings, so there is nothing to review")
    # prefer the planted double-order issue: absent in v2, so it can be verified there
    found.sort(key=lambda f: (f["rule"] != "repeated_submit", -f["priority"]))
    issue_from, rest = found[0], found[1:]
    for f in found[:4]:
        await review(api, first["run_id"], f["id"], "accepted", "Reproduced in the replay.")
    if len(rest) > 4:
        await review(api, first["run_id"], rest[-1]["id"], "rejected", "Intended behaviour for this client.")
    await api.post(f"/api/runs/{first['run_id']}/findings/{issue_from['id']}/notes",
                   {"content": "Seen by support too. Check the server logs for duplicates."})
    knowledge = f"/api/projects/{project}/knowledge"
    issue = await api.post(knowledge, {
        "item_type": "known_issue", "title": issue_from["title"][:160], "content": "Raised from the first checkout run.",
        "status": "in_progress", "owner": "Manoj Member", "run_id": first["run_id"], "finding_id": issue_from["id"]})
    if rest:
        await api.post(knowledge, {
            "item_type": "known_issue", "title": rest[0]["title"][:160], "content": "Still waiting for a fix.",
            "run_id": first["run_id"], "finding_id": rest[0]["id"]})
    for item_type, title, content in (
            ("handoff", "Check the payment step next", "Day 1 stopped at payment. Retest placing the order."),
            ("tester_note", "Test card only", "Use the demo card 4242 4242 4242 4242."),
            ("fix_note", "Order button fix in v2", "v2 disables the button and shows progress.")):
        await api.post(knowledge, {"item_type": item_type, "title": title, "content": content,
                                   "journey_id": "buy"})
    clusters = (await api.get(f"/api/runs/{first['run_id']}/issue-clusters"))["clusters"]
    if clusters:
        await api.patch(f"/api/issue-clusters/{clusters[0]['id']}/review",
                        {"status": "accepted", "comment": "Affects several participants."})
    print(f"      reviewed findings, added knowledge, validated {await validate_observations(api, ids, first['run_id'])}"
          " observations")

    second = await run_now(api, app, shop, "2/4 checkout v1, second session", version="v1", **common)
    await validate_observations(api, ids, second["run_id"])
    proposals = [p for t in ids for p in await api.get(f"/api/twins/{t}/proposals") if p["status"] == "pending"]
    if proposals:  # approve one, leave the others for the reviewer
        p = proposals[0]
        await api.post(f"/api/twins/{p['twin_id']}/proposals/{p['id']}/decision",
                       {"decision": "approved", "reason": "Two validated sessions support it."})
    note = ", approved one" if proposals else ""
    if decider == "mock":
        note = " (expected: mock observations never count as behaviour history; use --decider llm)"
    print(f"      {len(proposals)} evolution proposals{note}")
    await api.patch(f"/api/knowledge/{issue['id']}", {"status": "fixed", "reason": "Fix released in v2."})

    third = await run_now(api, app, shop, "3/4 checkout v2 (observations left pending)", version="v2", **common)
    current = await api.get(f"/api/knowledge/{issue['id']}")
    if any(a["run_id"] == third["run_id"] for a in current.get("absent_in", [])):
        await api.patch(f"/api/knowledge/{issue['id']}", {
            "status": "verified", "reason": "Not observed in the v2 run.", "verification_run_id": third["run_id"]})
        print("      known issue verified against v2")

    await run_now(api, app, shop, "4/4 sign-up, unreviewed", journey="register", version="v1",
                  personas=TWINS, project_id=project, decider=decider)
    queued = (await api.post("/api/runs", {**common, "version": "v1"}))["run_id"]
    await api.post(f"/api/runs/{queued}/cancel")
    print(f"  cancelled example: {queued}")


async def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--decider", choices=["mock", "llm"], default="mock")
    ap.add_argument("--password", help="password for the three demo accounts (default: random, printed once)")
    ap.add_argument("--local", action="store_true", help="use local files, ignoring the Supabase settings")
    args = ap.parse_args()
    password = args.password or secrets.token_urlsafe(9)
    if len(password) < 8:
        ap.error("the password needs at least 8 characters")
    if args.local:
        os.environ["SUPABASE_URL"] = os.environ["SUPABASE_KEY"] = ""
    config.load_env()
    os.environ.update(WORKER_ENABLED="0", ALLOW_SIGNUP="1")  # this process only

    from app.main import app

    shop = serve_shop()
    async with app.router.lifespan_context(app):
        store = app.state.store
        print(f"Seeding {type(store).__name__} with {args.decider} decisions")
        if any(u["email"] == OWNER for u in await store.list_records("user")):
            sys.exit(f"{OWNER} already exists: this store is seeded. See the top of seed.py to start again.")
        if any(r["status"] == "queued" for r in await store.list_runs(1000)):
            sys.exit("there are queued runs in this store; let them finish or cancel them first")
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://seed", timeout=None) as client:
            try:
                await seed(Api(client), app, shop, args.decider, password)
            finally:  # print even after a failure: the accounts may already exist
                print(f"\nSign in with {OWNER}, {MEMBER} or {VIEWER}\nPassword: {password}")
    print("Seed finished.")


if __name__ == "__main__":
    asyncio.run(main())
