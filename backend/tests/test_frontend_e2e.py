"""The built React app against a real server, driven in a browser; the LLM is replaced by test doubles.

Covers sign-up, workspaces and invitations, projects, demo-shop runs on v1 and v2, replay with network
evidence, findings review, notes and known issues, issue clusters, a Day-2 briefing and cancellation, an
external application with a custom journey, twins, comparison, analytics, settings, the activity log,
narrow screens, and an axe scan of every screen in light and dark mode.

Needs `npm install` and `npm run build` in frontend/; skipped otherwise. Set E2E_SHOTS=<folder> to keep
a screenshot of every screen.
"""
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

from conftest import PROVIDER_KEYS

BACKEND = Path(__file__).parent.parent
FRONTEND = BACKEND.parent / "frontend"
VITE = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"

pytestmark = pytest.mark.skipif(
    not (VITE.exists() and (FRONTEND / "dist" / "index.html").exists() and shutil.which("node")),
    reason="build the frontend first: npm install && npm run build")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url: str):
    for _ in range(60):
        try:
            httpx.get(url, timeout=2).raise_for_status()
            return
        except httpx.HTTPError:
            time.sleep(0.5)
    raise AssertionError(f"{url} did not start")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    api, web = free_port(), free_port()
    env = {**os.environ, "PORT": str(api), "RUNS_DIR": str(tmp_path_factory.mktemp("runs")), "RUN_TOKEN": "",
           "SUPABASE_URL": "", "SUPABASE_KEY": "", "WORKER_ENABLED": "1", "ALLOW_PRIVATE_TARGETS": "1",
           "SECRET_KEY": "e2e-secret", "ALLOW_SIGNUP": "1", "MAIL_FROM": "", "RESEND_API_KEY": "", "SMTP_HOST": "",
           **{name + suffix: "" for name in PROVIDER_KEYS for suffix in ("", "S")}}
    servers = [
        subprocess.Popen([sys.executable, "tests/fake_server.py"], cwd=BACKEND, env=env),
        subprocess.Popen(["node", str(VITE), "preview", "--host", "127.0.0.1", "--port", str(web), "--strictPort"],
                         cwd=FRONTEND, env={**env, "API_PROXY": f"http://127.0.0.1:{api}"}),
    ]
    try:
        wait_for(f"http://127.0.0.1:{api}/healthz")
        wait_for(f"http://127.0.0.1:{web}/")
        yield f"http://127.0.0.1:{web}", f"http://127.0.0.1:{api}"
    finally:
        for server in servers:
            server.terminate()
            server.wait(10)


AXE = (BACKEND / "vendor" / "axe.min.js").read_text(encoding="utf-8")
AXE_RUN = """async () => (await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa']}}))
  .violations.map(v => v.id + ': ' + v.nodes.slice(0, 3).map(n => n.target.join(' ')).join(', '))"""


def test_whole_product(site):
    web, api = site
    shots = os.environ.get("E2E_SHOTS")
    problems, violations, ids = [], [], {}

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900}, accept_downloads=True)
        page.set_default_timeout(20_000)
        page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
        page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text} @ {page.url}"))

        def snap(name):
            if shots:
                page.screenshot(path=str(Path(shots) / f"{name}.png"), full_page=True)

        def heading(text):
            expect(page.get_by_role("heading", level=1, name=text)).to_be_visible()

        def settled():
            expect(page.locator("main")).not_to_contain_text("Loading…")

        button = lambda name, where=None: (where or page).get_by_role("button", name=name, exact=True)

        def scan(label):
            page.wait_for_load_state("networkidle")
            page.evaluate(AXE)
            violations.extend(f"{label}: {v}" for v in page.evaluate(AXE_RUN))

        # --- sign up: the first account owns the default workspace ---
        page.goto(web)
        heading("Sign in")
        scan("sign-in")
        page.get_by_role("button", name="Create one").click()
        page.get_by_label("Your name").fill("Asha")
        page.get_by_label("Email").fill("asha@example.com")
        page.get_by_label("Password").fill("a good password")
        page.get_by_label("Workspace name (optional)").fill("Acme Agency")
        button("Create account").click()
        heading("Dashboard")
        expect(page.get_by_label("Workspace", exact=True)).to_have_value("default")

        page.goto(f"{web}/projects")
        page.get_by_role("link", name="Create project").click()  # the form lives on its own page
        heading("Create project")
        page.get_by_label("Name", exact=True).fill("Acme storefront")
        button("Create project").click()
        heading("Acme storefront")
        ids["project"] = page.url.rsplit("/", 1)[1]

        runs = {}
        for version in ("v1", "v2"):
            page.goto(f"{web}/runs/new?project={ids['project']}")
            settled()
            page.get_by_label("Demo shop version").select_option(version)
            expect(page.get_by_text("3 selected")).to_be_visible()
            if version == "v1":
                snap("new-run")
            button("Start run").click()
            page.wait_for_url(re.compile(r"/runs/\d{8}-"))
            runs[version] = page.url.rsplit("/", 1)[1]
            expect(page.get_by_role("link", name="Review findings")).to_be_visible(timeout=240_000)
        a, b = runs["v1"], runs["v2"]

        page.goto(f"{web}/runs/{a}")
        button("View report").click()
        expect(page.get_by_role("article", name="Report")).to_contain_text("UX findings report")
        for label, name in (("Download CSV", f"findings-{a}.csv"), ("Download PDF", f"report-{a}.pdf")):
            with page.expect_download() as download:
                button(label).click()
            assert download.value.suggested_filename == name
        assert Path(download.value.path()).read_bytes()[:4] == b"%PDF"
        snap("run-detail")

        # replay: network evidence of the slow submit
        page.goto(f"{web}/runs/{a}/replay?persona=first_time")
        heading("Journey replay")
        expect(page.get_by_text("Server records: the demo backend created")).to_be_visible()
        snap("replay-start")
        page.get_by_role("list", name="Timeline").get_by_role("button", name=re.compile('click "OK"')).first.click()
        expect(page.get_by_text(re.compile(r"none within \d+ ms"))).to_be_visible()
        expect(page.get_by_role("region", name=re.compile("Requests during step"))).to_contain_text("POST")
        page.keyboard.press("ArrowLeft")
        expect(page.get_by_role("heading", name=re.compile("^Step \\d+: click \"Next\"|^Step \\d+: type"))).to_be_visible()
        page.wait_for_function("() => [...document.images].length > 0 && [...document.images].every(i => i.complete && i.naturalWidth > 0)")
        snap("replay")

        # findings: review, note, known issue
        page.goto(f"{web}/runs/{a}/findings")
        first = page.locator("section.card").first
        button("Reject", first).click()
        expect(first.get_by_role("alert")).to_contain_text("Say why")
        first.get_by_label(re.compile("Review comment")).fill("Reproduced in replay")
        button("Accept", first).click()
        expect(first.locator(".badge", has_text="accepted")).to_be_visible()
        first.get_by_text("Evidence, scoring, notes and review history").click()
        expect(first).to_contain_text("Asha set accepted: Reproduced in replay")
        second = page.locator("section.card").nth(1)
        second.get_by_text("Evidence, scoring, notes and review history").click()
        expect(second).to_contain_text("fake-model")
        second.get_by_label(re.compile("^Note on")).fill("QA saw two orders in the admin panel")
        button("Add note", second).click()
        expect(second.get_by_text("QA saw two orders in the admin panel")).to_be_visible()
        button("Track as known issue", second).click()
        issue_link = second.get_by_role("list").get_by_role("link", name=re.compile("^Problem on"))
        expect(issue_link).to_be_visible()
        ids["knowledge"] = issue_link.get_attribute("href").rsplit("/", 1)[1]
        snap("findings")

        # common issues across participants
        page.goto(f"{web}/runs/{a}/clusters")
        heading("Common issues across participants")
        group = page.locator("section.card", has_text="participants").first
        button("Accept", group).click()
        expect(group.locator(".badge", has_text="accepted")).to_be_visible()
        button("Rebuild").click()
        expect(page.get_by_text("Nothing changed since the last build")).to_be_visible()
        snap("clusters")

        # tester knowledge on the project, then a Day-2 run that receives it, cancelled
        page.goto(f"{web}/projects/{ids['project']}")
        button("Notes and known issues").click()
        page.get_by_label("Type", exact=True).select_option("handoff")
        page.get_by_label("Title", exact=True).fill("Re-test checkout tomorrow")
        page.get_by_label("Details", exact=True).fill("The OK button sends two orders. Check after the fix.")
        button("Save").click()
        expect(page.get_by_role("link", name="Re-test checkout tomorrow").first).to_be_visible()
        button("Last 7 days and open work").click()
        expect(page.get_by_role("link", name="Re-test checkout tomorrow").first).to_be_visible()
        button("Search").click()
        page.get_by_label("Search text").fill("orders")
        page.get_by_role("main").get_by_role("button", name="Search").last.click()
        expect(page.get_by_role("link", name="Re-test checkout tomorrow").first).to_be_visible()
        snap("project-knowledge")

        page.goto(f"{web}/knowledge/{ids['knowledge']}")
        page.get_by_label("Status").select_option("in_progress")
        page.get_by_label("Reason for the change").fill("Developer picked it up")
        button("Save change").click()
        expect(page.get_by_text("status open → in_progress")).to_be_visible()
        snap("knowledge-item")

        page.goto(f"{web}/runs/new?project={ids['project']}")
        settled()
        button("Start run").click()
        page.wait_for_url(re.compile(r"/runs/\d{8}-"))
        day2 = page.url.rsplit("/", 1)[1]
        briefing = page.locator("section.card", has_text="Briefing given to the participants")
        expect(briefing).to_contain_text("Re-test checkout tomorrow")
        expect(briefing).to_contain_text("known issue")
        button("Cancel run").click()
        button("Yes, cancel run").click()  # cancelling cannot be undone, so the screen asks first
        expect(page.get_by_text(re.compile("^Cancelled"))).to_be_visible(timeout=120_000)

        # an external application with a custom journey
        page.goto(f"{web}/applications")
        page.get_by_role("link", name="Register application").click()
        heading("Register application")
        page.get_by_label("Name", exact=True).fill("Storefront staging")
        page.get_by_label("Environment 1 base URL").fill(f"{api}/shop/v1")
        button("Register application").click()
        heading("Storefront staging")
        ids["app"] = page.url.rsplit("/", 1)[1]
        button("Check now").click()
        expect(page.get_by_role("status").filter(has_text="reachable")).to_be_visible()
        page.get_by_role("link", name="Add journey").click()
        expect(page.get_by_role("button", name="Look at the site")).to_be_visible()  # the guided wizard comes first
        page.get_by_role("link", name="Fill in the full form instead").click()
        page.get_by_label("Name", exact=True).fill("Sign up")
        page.get_by_label(re.compile("^Goal")).fill("Create an account on the shop.")
        page.get_by_label("Start path").fill("register.html")
        page.get_by_label("Test data").fill("name=Test User\nemail=t@example.com\npassword=Passw0rd!x")
        page.get_by_label("The URL contains").fill("index.html")
        page.get_by_label("The page shows this text (optional)").fill("Gear up")
        button("Create journey").click()
        heading("Sign up")
        ids["journey"] = page.url.rsplit("/", 1)[1]
        page.goto(f"{web}/runs/new?application={ids['app']}")
        settled()
        page.get_by_label("Application version or build").fill("2.3.0")
        button("Check the start page").click()
        expect(page.get_by_role("status").filter(has_text="reachable")).to_be_visible()
        button("Start run").click()
        page.wait_for_url(re.compile(r"/runs/\d{8}-"))
        external = page.url.rsplit("/", 1)[1]
        expect(page.get_by_role("link", name="Review findings")).to_be_visible(timeout=180_000)
        expect(page.get_by_text("Storefront staging, Staging")).to_be_visible()
        expect(page.locator("td", has_text="completed").first).to_be_visible()

        # twins: validate an observation, edit (new version), duplicate, archive
        page.goto(f"{web}/twins/impatient?tab=observations")
        card = page.locator("section.card").first
        expect(card.get_by_role("button", name="Accept", exact=True)).to_be_visible()
        pending = page.locator("section.card").count()
        button("Accept", card).click()
        expect(page.locator("section.card")).to_have_count(pending - 1)
        for tab in ("Metrics", "Evolution", "Versions", "Profile"):
            button(tab).click()
            settled()
        page.get_by_role("link", name="Edit (new version)").click()
        page.get_by_label("Who is this person? (optional)").fill("Hurries through checkout")
        page.get_by_label("Why are you changing it?").fill("Clearer description")
        button("Save as version 2").click()
        expect(page.get_by_role("heading", name="Version 2")).to_be_visible()
        page.goto(f"{web}/twins/new")
        expect(page.get_by_role("button", name="Draft profile")).to_be_disabled()  # needs a description
        page.get_by_label("Describe the person to simulate").fill("A parent buying school shoes in a hurry")
        button("Draft profile").click()
        expect(page.get_by_role("alert").filter(has_text="no LLM API key")).to_be_visible()  # honest without a key
        problems[:] = [x for x in problems if "status of 400" not in x]  # the browser logs that expected 400
        page.get_by_role("button", name=re.compile("^Keyboard-only user")).click()  # a template fills the form
        expect(page.get_by_text(re.compile("using only the keyboard"))).to_be_visible()
        page.get_by_label("Phone").check()
        expect(page.get_by_text(re.compile("uses a phone"))).to_be_visible()
        page.goto(f"{web}/twins/impatient")
        page.get_by_role("link", name="Duplicate").click()
        button("Create tester").click()
        heading(re.compile(r"\(copy\)"))
        button("Archive").click()
        expect(page.get_by_text("Archived: this twin cannot be chosen")).to_be_visible()

        page.goto(f"{web}/compare?a={a}&b={b}")
        expect(page.get_by_text("Test conditions differ:")).to_be_visible()
        expect(page.get_by_role("heading", name=re.compile(r"^Only in B \(new in B\): 0"))).to_be_visible()
        snap("compare")

        page.goto(f"{web}/analytics?version=v1")
        expect(page.get_by_role("heading", name="Abandonment heatmap")).to_be_visible()
        page.locator(".heat button:enabled").first.click()
        expect(page.get_by_role("link", name=re.compile(r"Quick Decider.*, step"))).to_be_visible()

        page.goto(f"{web}/findings?")
        expect(page.get_by_text(re.compile(r"^\d+ findings\.$"))).to_be_visible()

        # settings: invitation for a read-only colleague
        page.goto(f"{web}/settings")
        expect(page.get_by_role("link", name="API keys and supported models")).to_be_visible()
        page.locator("#invite-role").select_option("viewer")
        button("Create invitation code").click()
        code = page.locator(".note.ok code").inner_text()
        snap("settings")

        # AI providers: the primary provider moves to the front of the order, and the choice is kept
        page.goto(f"{web}/ai-providers")
        first_stop = page.get_by_role("list", name="Screenshots: order tried").get_by_role("listitem").first
        expect(first_stop).to_contain_text("gemini")
        page.get_by_label("Primary provider for screenshots").select_option("anthropic")
        expect(first_stop).to_contain_text("claude-opus-5-5")  # previewed before it is saved
        button("Save primary providers").click()
        expect(button("Save primary providers")).to_be_disabled()
        page.reload()
        expect(page.get_by_label("Primary provider for screenshots")).to_have_value("anthropic")
        page.get_by_role("navigation", name="Providers").get_by_role("button", name="OpenRouter").click()
        expect(page.get_by_role("heading", name="OpenRouter", exact=True)).to_be_visible()
        page.get_by_label("New OpenRouter API keys").fill("or-key-one-0001, or-key-two-0002")
        expect(button("Add 2 OpenRouter keys")).to_be_enabled()
        snap("ai-providers")

        page.goto(f"{web}/audit")
        for action in ("project.created", "finding.accepted", "export.pdf", "run.cancel_requested", "application.created",
                       "member.invited", "knowledge.updated", "cluster.accepted", "llm_routing.changed"):
            expect(page.get_by_role("cell", name=action, exact=True).first).to_be_visible()

        page.goto(web)
        expect(page.get_by_text("Findings waiting for review")).to_be_visible()
        snap("dashboard")

        viewer = browser.new_page(viewport={"width": 1280, "height": 900})
        viewer.goto(web)
        viewer.get_by_role("button", name="Create one").click()
        viewer.get_by_label("Your name").fill("Viv")
        viewer.get_by_label("Email").fill("viv@example.com")
        viewer.get_by_label("Password").fill("another password")
        viewer.get_by_label("Invitation or setup code (optional)").fill(code)
        viewer.get_by_role("button", name="Create account", exact=True).click()
        expect(viewer.get_by_role("heading", level=1, name="Dashboard")).to_be_visible()
        viewer.goto(f"{web}/projects")
        expect(viewer.get_by_role("link", name="Acme storefront")).to_be_visible()
        expect(viewer.get_by_role("link", name="Create project")).to_have_count(0)
        viewer.goto(f"{web}/runs/{a}/findings")
        expect(viewer.get_by_role("button", name="Accept")).to_have_count(0)
        viewer.get_by_role("button", name="Sign out").click()
        expect(viewer.get_by_role("heading", level=1, name="Sign in")).to_be_visible()
        viewer.close()

        # narrow screens: no page wider than the window
        page.set_viewport_size({"width": 390, "height": 800})
        for path in ("/", f"/runs/{a}", f"/runs/{a}/replay", f"/runs/{a}/findings", f"/runs/{a}/clusters",
                     f"/projects/{ids['project']}", "/settings", "/twins/impatient?tab=metrics", "/ai-providers"):
            page.goto(web + path)
            settled()
            width = page.evaluate("document.documentElement.scrollWidth")
            assert width <= 392, f"{path} is {width}px wide"
        snap("narrow")

        # the app passes the same automated accessibility scan it applies to others
        page.set_viewport_size({"width": 1280, "height": 900})
        screens = ("/", "/projects", "/projects/new", f"/projects/{ids['project']}", f"/knowledge/{ids['knowledge']}",
                   "/applications", "/applications/new", f"/applications/{ids['app']}", "/journeys", f"/journeys/{ids['journey']}", "/journeys/new", "/runs",
                   "/runs/new", f"/runs/{a}", f"/runs/{a}/replay", f"/runs/{a}/findings", f"/runs/{a}/clusters",
                   f"/runs/{day2}", f"/runs/{external}", "/findings", "/twins", "/twins/new", "/start",
                   "/twins/impatient?tab=observations", "/analytics", f"/compare?a={a}&b={b}", "/ai-providers",
                   "/settings", "/audit")
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for path in screens:
                page.goto(web + path)
                settled()
                scan(f"{scheme} {path}")
        browser.close()

    assert not violations, "\n".join(violations)
    assert not problems, "\n".join(problems)
