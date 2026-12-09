"""Browser checks for the run summary, report view, rerun dialog with fix verification, project notifications and the
journeys list grouped by application, each with an axe scan. Same built app and fake-model server as test_frontend_e2e."""
import re
import shutil
import time

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

from test_frontend_e2e import AXE, AXE_RUN, FRONTEND, VITE, site  # noqa: F401  (site is a fixture)
from test_frontend_flows import sign_up

pytestmark = pytest.mark.skipif(
    not (VITE.exists() and (FRONTEND / "dist" / "index.html").exists() and shutil.which("node")),
    reason="build the frontend first: npm install && npm run build")


def wait_done(api, headers, run_id, seconds=240):
    end = time.time() + seconds
    while time.time() < end:
        run = httpx.get(f"{api}/api/runs/{run_id}", headers=headers).json()
        if run["status"] in ("done", "failed", "cancelled"):
            return run
        time.sleep(2)
    raise AssertionError("run did not finish")


def test_summary_report_rerun_notifications_and_grouped_journeys(site):
    web, api = site
    who = sign_up(api, "followups@example.com", "Fran")
    project = httpx.post(f"{api}/api/projects", json={"name": "Followups"}, headers=who).json()["id"]
    first = httpx.post(f"{api}/api/runs", json={"journey": "buy", "version": "v1", "project_id": project,
                                                "personas": ["first_time"]}, headers=who).json()["run_id"]
    assert wait_done(api, who, first)["status"] == "done"

    problems = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(20_000)

        def scan(label):
            page.wait_for_load_state("networkidle")
            page.evaluate(AXE)
            problems.extend(f"{label}: {v}" for v in page.evaluate(AXE_RUN))

        page.goto(web)
        page.get_by_label("Email").fill("followups@example.com")
        page.get_by_label("Password").fill("a good password")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_role("heading", level=1, name="Dashboard")).to_be_visible()

        # journeys grouped by application, and flat on request
        page.goto(f"{web}/journeys")
        expect(page.get_by_text("Built-in demo shop").first).to_be_visible()
        expect(page.locator("details.group").first).to_be_visible()
        scan("journeys grouped")
        page.get_by_role("switch", name="Group by application").uncheck()
        expect(page.locator("details.group")).to_have_count(0)

        # analytics has no real-user disclaimer and filters by application
        page.goto(f"{web}/analytics?application_id=demo-shop")
        expect(page.get_by_label("Application")).to_have_value("demo-shop")
        expect(page.get_by_text("not real-user")).to_have_count(0)
        scan("analytics")

        # the run summary card
        page.goto(f"{web}/runs/{first}")
        summary = page.locator("section.card", has=page.get_by_role("heading", name="Run summary"))
        expect(summary).to_contain_text("participants completed")
        expect(page.get_by_text("Report and export")).to_be_visible()
        scan("run page")

        # the report view
        page.get_by_role("button", name="View report", exact=True).click()
        report = page.get_by_role("article", name="Report")
        expect(report).to_contain_text("UX findings report")
        scan("report view")

        # rerun from a dialog; the dialog opens over the page and closes with Escape
        page.get_by_role("button", name="Quick rerun").click()
        dialog = page.get_by_role("dialog", name="Rerun this test")
        expect(dialog).to_be_visible()
        scan("rerun dialog")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        page.get_by_role("button", name="Quick rerun").click()
        dialog.get_by_label("Build or version to test (optional)").fill("v2")
        dialog.get_by_label("What was changed? (optional)").fill("Checkout button now submits.")
        dialog.get_by_role("button", name="Start rerun").click()
        page.wait_for_url(lambda url: re.search(r"/runs/\d{8}-", url) is not None and first not in url)
        second = page.url.rsplit("/", 1)[1].split("?")[0]
        assert second != first
        assert wait_done(api, who, second)["status"] == "done"
        page.reload()
        expect(page.get_by_text("Rerun of")).to_be_visible()
        expect(page.get_by_role("heading", name="Fix verification")).to_be_visible(timeout=30_000)
        # the change note reached the participants as context
        briefing = httpx.get(f"{api}/api/runs/{second}", headers=who).json()["request"]["briefing"]["text"]
        assert "Checkout button now submits." in briefing
        scan("fix verification")

        # project notifications: saved, validated; the test button stays disabled without recipients
        page.goto(f"{web}/projects/{project}")
        card = page.locator("section.card", has=page.get_by_role("heading", name="Notifications"))
        expect(card.get_by_role("button", name="Send test email")).to_be_disabled()
        card.get_by_label("Send the run summary to").fill("not-an-address")
        card.get_by_role("button", name="Save notifications").click()
        expect(card.get_by_role("alert")).to_contain_text("is not an email address")
        card.get_by_label("Send the run summary to").fill("qa@example.com\npm@example.com")
        card.get_by_label("Send when").select_option("failed")
        card.get_by_role("button", name="Save notifications").click()
        expect(page.get_by_text("Notification settings saved")).to_be_visible()
        scan("project notifications")
        browser.close()

    saved = httpx.get(f"{api}/api/projects/{project}", headers=who).json()
    assert saved["notify_emails"] == ["qa@example.com", "pm@example.com"] and saved["notify_on"] == "failed"
    assert not problems, problems
