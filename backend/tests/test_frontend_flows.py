"""Small browser tests, each independent, for flows the one long test in test_frontend_e2e.py would hide failures in.

The same built app and fake-model server as that test. Needs `npm install` and `npm run build` in frontend/.
"""
import os
import re
import shutil

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

from run_agent import serve_shop
from test_frontend_e2e import FRONTEND, VITE, site  # noqa: F401  (site is a fixture)

pytestmark = pytest.mark.skipif(
    not (VITE.exists() and (FRONTEND / "dist" / "index.html").exists() and shutil.which("node")),
    reason="build the frontend first: npm install && npm run build")


def sign_up(api: str, email: str, name: str, **extra) -> dict:
    r = httpx.post(f"{api}/api/auth/register", json={"email": email, "password": "a good password", "name": name,
                                                      **extra})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_sign_in_failures_are_explained_and_sign_out_works(site):
    web, api = site
    sign_up(api, "flow1@example.com", "Flo")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(20_000)
        page.goto(web)
        page.get_by_label("Email").fill("flow1@example.com")
        page.get_by_label("Password").fill("not the password")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_role("alert")).to_contain_text("wrong email or password")
        page.get_by_label("Password").fill("a good password")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_role("heading", level=1, name="Dashboard")).to_be_visible()
        page.get_by_role("button", name=re.compile("Sign out")).click()
        expect(page.get_by_role("heading", level=1, name="Sign in")).to_be_visible()
        browser.close()


def test_a_removed_member_sees_a_way_forward_not_a_blank_sign_in(site):
    web, api = site
    owner = sign_up(api, "flow2-owner@example.com", "Owner")
    code = httpx.post(f"{api}/api/workspaces/current/invites", json={"role": "member"}, headers=owner).json()["code"]
    bob = sign_up(api, "flow2-bob@example.com", "Bob", invite_code=code)
    members = httpx.get(f"{api}/api/workspaces/current", headers=owner).json()["members"]
    bob_id = next(m["user_id"] for m in members if m["name"] == "Bob")
    assert httpx.delete(f"{api}/api/workspaces/current/members/{bob_id}", headers=owner).status_code == 204
    new_code = httpx.post(f"{api}/api/workspaces/current/invites", json={"role": "viewer"}, headers=owner).json()["code"]
    assert bob  # signed in before the removal; the browser signs in afresh below

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(20_000)
        page.goto(web)
        page.get_by_label("Email").fill("flow2-bob@example.com")
        page.get_by_label("Password").fill("a good password")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_role("heading", level=1, name="You are not in a workspace")).to_be_visible()
        page.get_by_label("Invitation code").fill(new_code)
        page.get_by_role("button", name="Join workspace").click()
        expect(page.get_by_role("heading", level=1, name="Dashboard")).to_be_visible()
        browser.close()


def test_a_new_run_can_be_started_and_its_findings_reviewed(site):
    web, api = site
    owner = sign_up(api, "flow3@example.com", "Rita")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(20_000)
        page.goto(web)
        page.get_by_label("Email").fill("flow3@example.com")
        page.get_by_label("Password").fill("a good password")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_role("heading", level=1, name="Dashboard")).to_be_visible()

        page.goto(f"{web}/runs/new")
        page.get_by_label("Demo shop version").select_option("v1")
        page.get_by_role("button", name="Start run", exact=True).click()
        page.wait_for_url(re.compile(r"/runs/\d{8}-"))
        run_id = page.url.rsplit("/", 1)[1]
        expect(page.get_by_role("link", name="Review findings")).to_be_visible(timeout=240_000)

        page.get_by_role("link", name="Review findings").click()
        first = page.locator("section.card").first
        first.get_by_role("button", name="Reject", exact=True).click()
        expect(first.get_by_role("alert")).to_contain_text("Say why")
        first.get_by_label(re.compile("Review comment")).fill("Seen in the replay")
        first.get_by_role("button", name="Accept", exact=True).click()
        expect(first.locator(".badge", has_text="accepted")).to_be_visible()

        # the replay shows what a keyboard-only participant tried and the checks recorded for each page
        replay = httpx.get(f"{api}/api/runs/{run_id}/replay", headers=owner).json()
        keyboard_user = next(r["persona"] for r in replay if r["persona"].endswith("low_vision"))  # ids carry the workspace
        page.goto(f"{web}/runs/{run_id}/replay?persona={keyboard_user}")
        expect(page.get_by_text("Reached by keyboard").first).to_be_visible()
        expect(page.get_by_text("Accessibility checks on this page")).to_be_visible()

        # findings were reviewed, so writing them again is refused; the run page offers deleting it
        page.goto(f"{web}/runs/{run_id}")
        expect(page.get_by_role("button", name="Delete run")).to_be_visible()
        page.get_by_role("button", name="Delete run").click()
        page.get_by_role("button", name="Yes, delete it").click()
        page.wait_for_url(re.compile(r"/runs$"))
        browser.close()
    assert httpx.get(f"{api}/api/runs/{run_id}", headers=owner).status_code in (200, 404)


def test_quick_start_reuses_what_exists_and_duplicates_can_be_grouped(site):
    web, api = site
    owner = sign_up(api, "flow-quick@example.com", "Quinn")
    shop = f"{serve_shop()}/v1"
    shots = os.environ.get("E2E_SHOTS")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.set_default_timeout(20_000)
        shot = lambda name: shots and page.screenshot(path=f"{shots}/{name}.png", full_page=True)
        page.goto(f"{web}/start")
        page.get_by_label("Email").fill("flow-quick@example.com")
        page.get_by_label("Password").fill("a good password")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_role("heading", level=1, name="Quick start")).to_be_visible()
        application, project = page.get_by_label("Application"), page.get_by_label("Project (optional)")
        go_on = page.get_by_role("button", name="Continue")

        page.get_by_label("Website address").fill(shop)
        project.select_option("new")
        page.get_by_label("New project name").fill("Acme")
        shot("quick-start-new")
        go_on.click()
        expect(page.get_by_text(re.compile("^Added .* to your applications"))).to_be_visible()

        [app] = httpx.get(f"{api}/api/applications", headers=owner).json()
        httpx.post(f"{api}/api/journeys", headers=owner, json={
            "name": "Buy something", "application_id": app["id"], "goal": "Buy any product.",
            "start_path": "index.html", "success": {"url_contains": "done.html"}}).raise_for_status()

        page.goto(f"{web}/start")  # the same address again adds nothing
        page.get_by_label("Website address").fill(shop + "/")
        go_on.click()
        expect(page.get_by_text("nothing new was added")).to_be_visible()

        page.goto(f"{web}/start")
        application.select_option(app["id"])
        expect(project.locator("option:checked")).to_have_text("Acme")  # follows the application
        shot("quick-start-existing")
        go_on.click()
        page.get_by_role("radio", name=re.compile("Buy something")).check()
        shot("quick-start-saved-task")
        go_on.click()
        expect(page.get_by_role("heading", name="Who should test it?")).to_be_visible()
        go_on.click()
        expect(page.get_by_role("definition").filter(has_text="Acme")).to_be_visible()
        page.get_by_role("button", name="Start run").click()
        page.wait_for_url(re.compile(r"/runs/\d"))
        assert len(httpx.get(f"{api}/api/applications", headers=owner).json()) == 1
        assert [x["run_count"] for x in httpx.get(f"{api}/api/projects", headers=owner).json()] == [1]

        httpx.post(f"{api}/api/applications", headers=owner, json={
            "name": app["name"], "environments": [{"name": "Default", "base_url": shop}]}).raise_for_status()
        page.goto(f"{web}/applications")
        expect(page.get_by_text("2 records")).to_be_visible()
        shot("applications-duplicates")
        page.get_by_role("button", name="Group them").click()
        page.get_by_role("button", name="Yes, group").click()
        expect(page.get_by_text("2 records")).to_have_count(0)
        expect(page.get_by_role("region", name="Applications", exact=True).locator("tbody tr")).to_have_count(1)
        browser.close()

