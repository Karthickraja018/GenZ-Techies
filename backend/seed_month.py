"""Add one month of realistic team activity to the store, as if a QA team had used PersonaPilot for 30 days.

Usage (from backend/, with the API server STOPPED and no deployed server using the same Supabase project,
because a running worker would take the seed's runs or mark them stale):
  python seed_month.py                    # Supabase if .env names it; mock decisions, no LLM quota
  python seed_month.py --local            # local files (RUNS_DIR, default runs/)
  python seed_month.py --decider llm      # real LLM: about 15 runs, several hundred decisions
  python seed_month.py --password '...'   # choose the password of the four accounts (default: random)

It drives the real API in process, like seed.py, but under a simulated clock: every action is stamped on a
working day of the last 30 days (run ids, created_at, reviews, knowledge revisions, audit log). Runs are real
browser runs on the bundled demo shop, so replays and screenshots exist. It only ADDS data: one new workspace
("Brightcart Retail - UX QA") with four accounts, four projects, an application, a custom journey, twins,
about 15 runs, reviews, tester knowledge and cluster reviews. Existing workspaces are not touched.
It refuses to run twice (the owner account already exists). Takes about 6 minutes with mock decisions.
"""
import argparse
import asyncio
import datetime as dt
import os
import random
import secrets
import sys
import time

import httpx

from app import config
from run_agent import serve_shop
from seed import Api, findings_of, review, run_now, validate_observations

WORKSPACE = "Brightcart Retail - UX QA"
PEOPLE = {  # key: (email, name, role)
    "maya": ("maya.lead@example.com", "Maya Raman", "owner"),
    "arjun": ("arjun.tester@example.com", "Arjun Mehta", "member"),
    "sofia": ("sofia.ux@example.com", "Sofia Lind", "member"),
    "daniel": ("daniel.pm@example.com", "Daniel Okafor", "viewer"),
}
PRESETS = ["first_time", "low_vision", "impatient"]
SHOP_URL = "http://127.0.0.1:8000/shop"  # where `uvicorn app.main:app --port 8000` serves the demo shop
ACCEPT_NOTES = ["Reproduced in the replay.", "Confirmed on staging.", "Matches support tickets this week.",
                "Seen by two participants; real problem.", "Agreed, needs a fix before release."]
REJECT_NOTES = ["Intended behaviour for this client.", "Duplicate of an accepted finding.",
                "Out of scope for this release.", "Test-data artefact, not a UX issue."]


class Clock:
    """Replaces time.time and friends so the app stamps records with a past date that still moves forward."""

    def __init__(self, days: list[dt.date]):
        self.days, self.offset, self.rand = days, 0.0, random.Random(2026)
        self.real = (time.time, time.localtime, time.gmtime, time.strftime)

    def now(self) -> float:
        return self.real[0]() + self.offset

    def install(self):
        real_time, real_local, real_gm, real_strf = self.real
        self.offset = dt.datetime.combine(self.days[0], dt.time(0, 0)).timestamp() - real_time()  # day 1, 00:00
        time.time = self.now
        time.localtime = lambda secs=None: real_local(self.now() if secs is None else secs)
        time.gmtime = lambda secs=None: real_gm(self.now() if secs is None else secs)
        time.strftime = lambda fmt, t=None: real_strf(fmt, time.localtime() if t is None else t)

    def restore(self):
        time.time, time.localtime, time.gmtime, time.strftime = self.real

    def at(self, day: int, hhmm: str) -> str:
        """Move to working day `day` at about hh:mm local time. Never moves backwards."""
        h, m = map(int, hhmm.split(":"))
        target = dt.datetime.combine(self.days[day], dt.time(h, m)).timestamp() + self.rand.uniform(0, 300)
        if target > self.now():
            self.offset = target - self.real[0]()
        return time.strftime("%a %d %b %H:%M")


class Team:
    """One signed-in Api per person; signs in again before the 7-day session expires in simulated time."""

    def __init__(self, client: httpx.AsyncClient, password: str):
        self.client, self.password, self.workspace = client, password, None
        self.apis: dict[str, tuple[Api, float]] = {}

    def _use(self, key: str, session: dict) -> Api:
        api = Api(self.client)
        api.headers = {"Authorization": f"Bearer {session['token']}", "X-Workspace": self.workspace}
        self.apis[key] = (api, time.time())
        return api

    async def register(self, key: str, **extra) -> dict:
        email, name, _ = PEOPLE[key]
        session = await Api(self.client).post("/api/auth/register",
                                              {"email": email, "name": name, "password": self.password, **extra})
        self.workspace = self.workspace or session["workspaces"][0]["id"]
        self._use(key, session)
        return session

    async def __call__(self, key: str) -> Api:
        api, since = self.apis.get(key, (None, 0.0))
        if api is None or time.time() - since > 5 * 86400:
            session = await Api(self.client).post("/api/auth/login",
                                                  {"email": PEOPLE[key][0], "password": self.password})
            api = self._use(key, session)
        return api


async def triage(api: Api, run_id: str, accept: int, reject: int = 0) -> list[dict]:
    """Accept the highest-priority findings and reject a few low ones, as a reviewer would."""
    found = sorted(await findings_of(api, run_id), key=lambda f: -f["priority"])
    for f in found[:accept]:
        await review(api, run_id, f["id"], "accepted", random.choice(ACCEPT_NOTES))
    for f in found[accept:][-reject:] if reject else []:
        await review(api, run_id, f["id"], "rejected", random.choice(REJECT_NOTES))
    print(f"      reviewed {min(accept, len(found))} accepted, {min(reject, max(0, len(found) - accept))} rejected"
          f" of {len(found)}")
    return found


async def accept_cluster(api: Api, run_id: str, status: str = "accepted", comment: str = "Affects several twins."):
    clusters = (await api.get(f"/api/runs/{run_id}/issue-clusters"))["clusters"]
    if clusters:
        await api.patch(f"/api/issue-clusters/{clusters[0]['id']}/review", {"status": status, "comment": comment})
    return clusters


async def raise_issue(api: Api, project: str, run_id: str, finding: dict, owner: str, content: str) -> dict:
    return await api.post(f"/api/projects/{project}/knowledge", {
        "item_type": "known_issue", "title": finding["title"][:160], "content": content, "owner": owner,
        "run_id": run_id, "finding_id": finding["id"]})


async def note(api: Api, project: str, item_type: str, title: str, content: str, journey: str = "buy"):
    await api.post(f"/api/projects/{project}/knowledge",
                   {"item_type": item_type, "title": title, "content": content, "journey_id": journey})


async def verify_if_absent(api: Api, issue: dict, run_id: str) -> bool:
    current = await api.get(f"/api/knowledge/{issue['id']}")
    if current["status"] != "verified" and any(a["run_id"] == run_id for a in current.get("absent_in", [])):
        await api.patch(f"/api/knowledge/{issue['id']}", {
            "status": "verified", "reason": "Not observed in the v2 run.", "verification_run_id": run_id})
        print("      known issue verified against v2")
        return True
    return False


async def seed(team: Team, app, shop: str, clock: Clock, decider: str):
    run = lambda api, label, **body: run_now(api, app, shop, label, decider=decider, **body)  # noqa: E731

    # ---- Week 1: set-up and first baseline ----------------------------------------------------------------
    print(f"[{clock.at(0, '09:30')}] Maya creates the workspace and invites the team")
    await team.register("maya", workspace_name=WORKSPACE)
    for key, hhmm in (("arjun", "10:05"), ("sofia", "10:20"), ("daniel", "11:10")):
        code = (await (await team("maya")).post("/api/workspaces/current/invites", {"role": PEOPLE[key][2]}))["code"]
        clock.at(0, hhmm)
        await team.register(key, invite_code=code)

    print(f"[{clock.at(0, '10:40')}] Projects, application and custom journey")
    maya = await team("maya")
    checkout = (await maya.post("/api/projects", {
        "name": "Checkout conversion", "client_label": "Brightcart web store",
        "description": "Find what stops shoppers between product page and order confirmation; compare v1 and v2."}))["id"]
    signup = (await maya.post("/api/projects", {
        "name": "Account sign-up", "client_label": "Brightcart web store",
        "description": "Registration form: labels, error messages and password rules."}))["id"]
    application = (await maya.post("/api/applications", {
        "name": "Brightcart Web Store", "project_id": checkout,
        "description": "The bundled demo shop registered as an external app. Runs on it need ALLOW_PRIVATE_TARGETS=1.",
        "environments": [{"name": "Staging (v1)", "base_url": f"{SHOP_URL}/v1"},
                         {"name": "Production (v2)", "base_url": f"{SHOP_URL}/v2"}]}))["id"]
    clock.at(0, "11:20")
    arjun = await team("arjun")
    journey = {"name": "Open a product and add it to the bag", "application_id": application,
               "goal": "Find a product, open its page and add it to the bag.", "start_path": "index.html",
               "success": {"url_contains": "cart.html"}, "max_steps": 15, "reference_actions": 3,
               "direct_path": ["index.html", "product.html", "cart.html"]}
    journey_id = (await arjun.post("/api/journeys", journey))["id"]

    print(f"[{clock.at(0, '14:00')}] First baseline with preset personas")
    r1 = await run(arjun, "run 1: checkout v1, personas", journey="buy", version="v1", personas=PRESETS,
                   project_id=checkout)
    clock.at(0, "16:10")
    await triage(await team("sofia"), r1["run_id"], accept=3, reject=1)

    print(f"[{clock.at(1, '09:45')}] Twins: workspace presets and a custom keyboard twin")
    arjun = await team("arjun")
    known = {t["id"] for t in await arjun.get("/api/twins")}
    twins = [t if t in known else f"{team.workspace}_{t}" for t in PRESETS]
    keyboard_profile = {"name": "Keyboard Professional", "description": "Power user who never touches the mouse.",
                        "experience_level": "expert", "goals": {"primary": "Finish the task using only the keyboard"},
                        "abilities": {"technical_literacy": "high", "interaction": ["keyboard"],
                                      "accessibility_needs": ["visible focus"]},
                        "browser": {"keyboard_only": True}}
    keyboard = (await arjun.post("/api/twins", {"profile": keyboard_profile}))["id"]

    print(f"[{clock.at(1, '11:00')}] Twin session 1")
    r2 = await run(arjun, "run 2: checkout v1, twins", journey="buy", version="v1", twins=twins, project_id=checkout)
    clock.at(1, "14:30")
    sofia = await team("sofia")
    found = await triage(sofia, r2["run_id"], accept=4, reject=1)
    found.sort(key=lambda f: (f["rule"] != "repeated_submit", -f["priority"]))  # the planted double order
    checkout_issue = await raise_issue(sofia, checkout, r2["run_id"], found[0], "Arjun Mehta",
                                       "Raised from the first twin session. Dev ticket BC-112.") if found else None
    if found:
        await sofia.post(f"/api/runs/{r2['run_id']}/findings/{found[0]['id']}/notes",
                         {"content": "Support saw duplicate orders last month too. Check the order logs."})
    await accept_cluster(sofia, r2["run_id"])
    print(f"      validated {await validate_observations(sofia, twins, r2['run_id'])} observations")

    print(f"[{clock.at(2, '10:30')}] Sign-up baseline")
    arjun = await team("arjun")
    r3 = await run(arjun, "run 3: sign-up v1, personas", journey="register", version="v1", personas=PRESETS,
                   project_id=signup)
    clock.at(2, "13:15")
    sofia = await team("sofia")
    found = await triage(sofia, r3["run_id"], accept=3, reject=1)
    signup_issue = await raise_issue(sofia, signup, r3["run_id"], found[0], "Sofia Lind",
                                     "Error text does not say what is wrong. Dev ticket BC-118.") if found else None
    clock.at(2, "15:00")
    await note(arjun, checkout, "tester_note", "Test card only", "Use the demo card 4242 4242 4242 4242.")
    await note(arjun, signup, "tester_note", "Throwaway emails", "Use qa+<date>@example.com for sign-up runs.",
               journey="register")

    print(f"[{clock.at(3, '09:50')}] Accessibility project")
    maya = await team("maya")
    a11y = (await maya.post("/api/projects", {
        "name": "Accessibility audit (WCAG 2.2 AA)", "client_label": "Brightcart web store",
        "description": "Low-vision and keyboard-only participants on the checkout path."}))["id"]
    clock.at(3, "11:00")
    a11y_twins = [twins[1], keyboard]
    r4 = await run(await team("arjun"), "run 4: a11y checkout v1", journey="buy", version="v1", twins=a11y_twins,
                   project_id=a11y)
    clock.at(3, "15:40")
    await triage(await team("sofia"), r4["run_id"], accept=5)

    print(f"[{clock.at(4, '11:30')}] Friday: campaign project, week-1 hand-off")
    campaign = (await (await team("maya")).post("/api/projects", {
        "name": "Holiday campaign landing", "description": "Landing page for the December campaign."}))["id"]
    clock.at(4, "16:30")
    await note(await team("sofia"), checkout, "handoff", "Week 1 hand-off",
               "Baseline done on v1. Double order on payment is the top issue; payment step needs a retest.")

    # ---- Week 2: repeat sessions while the fixes are built ------------------------------------------------
    print(f"[{clock.at(5, '10:00')}] Twin session 2")
    r5 = await run(await team("arjun"), "run 5: checkout v1, twins", journey="buy", version="v1", twins=twins,
                   project_id=checkout)
    clock.at(5, "14:00")
    sofia = await team("sofia")
    await triage(sofia, r5["run_id"], accept=3, reject=1)
    await validate_observations(sofia, twins, r5["run_id"])
    if checkout_issue:
        await (await team("arjun")).patch(f"/api/knowledge/{checkout_issue['id']}",
                                          {"status": "in_progress", "reason": "Dev team picked up BC-112."})

    print(f"[{clock.at(6, '09:40')}] Twin edit and sign-up session 2")
    sofia = await team("sofia")
    await sofia.patch(f"/api/twins/{keyboard}", {
        "profile": {**keyboard_profile, "tendencies": {"patience": 35}}, "expected_version": 1,
        "change_reason": "User interviews: keyboard users give up sooner than we assumed."})
    clock.at(6, "11:00")
    r6 = await run(await team("arjun"), "run 6: sign-up v1, personas", journey="register", version="v1",
                   personas=["first_time", "impatient"], project_id=signup)
    clock.at(6, "15:20")
    await triage(sofia, r6["run_id"], accept=2, reject=1)
    if signup_issue:
        await sofia.patch(f"/api/knowledge/{signup_issue['id']}",
                          {"status": "in_progress", "reason": "Copy changes agreed with the content team."})

    print(f"[{clock.at(7, '10:15')}] Baseline without behaviour history; journey edit")
    arjun = await team("arjun")
    r7 = await run(arjun, "run 7: checkout v1, no history", journey="buy", version="v1", twins=twins,
                   use_history=False, project_id=checkout)
    clock.at(7, "13:30")
    await triage(await team("sofia"), r7["run_id"], accept=2)
    await arjun.patch(f"/api/journeys/{journey_id}", {**journey, "max_steps": 20, "expected_version": 1,
                                                      "change_reason": "Allow slower participants."})

    print(f"[{clock.at(8, '09:30')}] Campaign cancelled, project archived")
    await (await team("maya")).patch(f"/api/projects/{campaign}", {"archived": True})
    clock.at(8, "14:00")
    await note(await team("arjun"), checkout, "tester_note", "Coupon field moves focus",
               "Typing in the coupon field jumps focus to the top of the page on v1.")

    print(f"[{clock.at(9, '11:00')}] Accessibility session 2, week-2 hand-off")
    r8 = await run(await team("arjun"), "run 8: a11y checkout v1", journey="buy", version="v1", twins=a11y_twins,
                   project_id=a11y)
    clock.at(9, "15:00")
    sofia = await team("sofia")
    await triage(sofia, r8["run_id"], accept=4, reject=1)
    await accept_cluster(sofia, r8["run_id"], comment="Same contrast problem for both participants.")
    clock.at(9, "16:45")
    await note(sofia, checkout, "handoff", "Week 2 hand-off",
               "Fixes for BC-112 and BC-118 are in the v2 build. Retest both on Monday.")

    # ---- Week 3: v2 released, verify the fixes -----------------------------------------------------------
    print(f"[{clock.at(10, '09:20')}] v2 released")
    arjun = await team("arjun")
    await note(arjun, checkout, "fix_note", "Order button fix in v2", "v2 disables the button and shows progress.")
    if checkout_issue:
        await arjun.patch(f"/api/knowledge/{checkout_issue['id']}",
                          {"status": "fixed", "reason": "Fix released in v2.", "app_version": "v2"})
    clock.at(10, "10:30")
    r9 = await run(arjun, "run 9: checkout v2, twins", journey="buy", version="v2", twins=twins, project_id=checkout)
    clock.at(10, "14:10")
    sofia = await team("sofia")
    await triage(sofia, r9["run_id"], accept=2, reject=1)
    if checkout_issue:
        await verify_if_absent(sofia, checkout_issue, r9["run_id"])
    await validate_observations(sofia, twins, r9["run_id"])

    print(f"[{clock.at(11, '10:00')}] Sign-up on v2")
    r10 = await run(await team("arjun"), "run 10: sign-up v2, personas", journey="register", version="v2",
                    personas=PRESETS, project_id=signup)
    clock.at(11, "13:45")
    sofia = await team("sofia")
    await triage(sofia, r10["run_id"], accept=2, reject=1)
    if signup_issue:
        await sofia.patch(f"/api/knowledge/{signup_issue['id']}",
                          {"status": "fixed", "reason": "New error texts released in v2.", "app_version": "v2"})
        await verify_if_absent(sofia, signup_issue, r10["run_id"])

    print(f"[{clock.at(12, '10:30')}] Pilot twin for older shoppers")
    senior = (await (await team("sofia")).post("/api/twins", {"profile": {
        **keyboard_profile, "name": "Senior Shopper (pilot)", "description": "Occasional online shopper, 70+.",
        "experience_level": "beginner", "abilities": {"technical_literacy": "low", "interaction": ["mouse"],
                                                    "accessibility_needs": ["large text"]},
        "browser": {"keyboard_only": False}}}))["id"]

    print(f"[{clock.at(13, '11:00')}] Accessibility on v2")
    r11 = await run(await team("arjun"), "run 11: a11y checkout v2", journey="buy", version="v2", twins=a11y_twins,
                    project_id=a11y)
    clock.at(13, "15:00")
    await triage(await team("sofia"), r11["run_id"], accept=3, reject=1)

    print(f"[{clock.at(14, '15:30')}] Friday: pilot twin retired, week-3 hand-off, PM checks the dashboard")
    sofia = await team("sofia")
    await sofia.post(f"/api/twins/{senior}/status", {"active": False, "reason": "Pilot ended; profile too vague."})
    await note(sofia, a11y, "handoff", "Week 3 hand-off",
               "v2 fixes verified. Contrast on the payment step is still open for low-vision users.")
    clock.at(14, "16:20")
    await (await team("daniel")).get("/api/dashboard")

    # ---- Week 4: regression runs; the last ones are left for review ------------------------------------
    print(f"[{clock.at(15, '10:00')}] Regression on v2")
    r12 = await run(await team("arjun"), "run 12: checkout v2, twins", journey="buy", version="v2", twins=twins,
                    project_id=checkout)
    clock.at(15, "13:30")
    sofia = await team("sofia")
    await triage(sofia, r12["run_id"], accept=2)
    await accept_cluster(sofia, r12["run_id"], "resolved", "Fixed in v2; kept for the release report.")

    print(f"[{clock.at(16, '10:45')}] Sign-up regression")
    r13 = await run(await team("arjun"), "run 13: sign-up v2, personas", journey="register", version="v2",
                    personas=PRESETS, project_id=signup)
    clock.at(16, "14:00")
    await triage(await team("sofia"), r13["run_id"], accept=1)

    print(f"[{clock.at(17, '09:15')}] A queued run cancelled by mistake-check")
    maya = await team("maya")
    queued = (await maya.post("/api/runs", {"journey": "buy", "version": "v1", "twins": twins, "project_id": checkout,
                                            "decider": decider}))["run_id"]
    await maya.post(f"/api/runs/{queued}/cancel")
    print(f"      cancelled {queued}")

    print(f"[{clock.at(18, '11:00')}] Accessibility check of the legacy v1 checkout, still live (partly reviewed)")
    r14 = await run(await team("arjun"), "run 14: a11y checkout v1 (legacy)", journey="buy", version="v1",
                    twins=a11y_twins, project_id=a11y)
    clock.at(18, "16:00")
    await triage(await team("sofia"), r14["run_id"], accept=1)

    print(f"[{clock.at(19, '10:30')}] Latest run on the legacy v1 checkout, waiting for review")
    await run(await team("arjun"), "run 15: checkout v1 legacy, twins (unreviewed)", journey="buy", version="v1",
              twins=twins, project_id=checkout)
    clock.at(19, "16:30")
    await (await team("daniel")).get("/api/dashboard")


def working_days() -> list[dt.date]:
    """Weekdays of the last 30 days, excluding today (computed before the clock is replaced)."""
    today = dt.date.today()
    days = [today - dt.timedelta(days=n) for n in range(30, 0, -1)]
    return [d for d in days if d.weekday() < 5][-20:]


async def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--decider", choices=["mock", "llm"], default="mock")
    ap.add_argument("--password", help="password for the four accounts (default: random, printed once)")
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

    shop, clock = serve_shop(), Clock(working_days())
    owner = PEOPLE["maya"][0]
    async with app.router.lifespan_context(app):
        store = app.state.store
        print(f"Seeding one month into {type(store).__name__} with {args.decider} decisions "
              f"({clock.days[0]:%d %b} to {clock.days[-1]:%d %b})")
        if any(u["email"] == owner for u in await store.list_records("user")):
            sys.exit(f"{owner} already exists: this month is already seeded.")
        if any(r["status"] == "queued" for r in await store.list_runs(1000)):
            sys.exit("there are queued runs in this store; let them finish or cancel them first")
        transport = httpx.ASGITransport(app=app)
        started = time.time()
        async with httpx.AsyncClient(transport=transport, base_url="http://seed", timeout=None) as client:
            clock.install()
            try:
                await seed(Team(client, password), app, shop, clock, args.decider)
            finally:  # print even after a failure: the accounts may already exist
                clock.restore()
                print(f"\nWorkspace: {WORKSPACE}")
                for email, name, role in PEOPLE.values():
                    print(f"  {role:<7} {email:<28} {name}")
                print(f"Password (all four): {password}")
    print(f"Seed finished in {(time.time() - started) / 60:.0f} min.")


if __name__ == "__main__":
    asyncio.run(main())
