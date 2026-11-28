"""Record the live demo as a video: a real-LLM run on shop v1 with 3 twins, then a tour of the results.

Needs the API (port 8000) and the frontend (port 5173) running. The password is read from the environment so it
never appears in a file or on screen (sign-in happens before recording starts).

    $env:DEMO_EMAIL = "demo.owner@example.com"; $env:DEMO_PASSWORD = "..."
    python record_demo.py                      # live LLM run, then the tour
    python record_demo.py --run <run id>       # tour an existing run only (fallback, no LLM quota)

The video (.webm, browser only, no audio) is written to ../demo-recordings/.
"""
import argparse
import os
import re
import shutil
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

OUT = Path(__file__).parent.parent / "demo-recordings"
CAPTION = """text => {
  let el = document.getElementById('demo-caption');
  if (!el) {
    el = document.createElement('div');
    el.id = 'demo-caption';
    el.style.cssText = 'position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:99999;max-width:80%;'
      + 'background:rgba(17,24,39,.92);color:#fff;font:600 20px/1.35 system-ui,sans-serif;padding:12px 22px;'
      + 'border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.35);text-align:center;pointer-events:none';
    document.body.appendChild(el);
  }
  el.textContent = text;
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", default="http://localhost:5173")
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--project", default="Checkout: live LLM demo", help="project name for the new run")
    ap.add_argument("--run", help="tour this existing run instead of starting a live one")
    ap.add_argument("--headed", action="store_true", help="show the browser while recording")
    args = ap.parse_args()

    email, password = os.environ.get("DEMO_EMAIL", "demo.owner@example.com"), os.environ["DEMO_PASSWORD"]
    login = httpx.post(f"{args.api}/api/auth/login", json={"email": email, "password": password}, timeout=30)
    login.raise_for_status()
    session = login.json()
    workspace = session["workspaces"][0]["id"]
    headers = {"Authorization": f"Bearer {session['token']}", "X-Workspace": workspace}
    projects = httpx.get(f"{args.api}/api/projects", headers=headers, timeout=30).json()
    project = next((p["id"] for p in projects if p["name"] == args.project), "")
    runs = httpx.get(f"{args.api}/api/runs", headers=headers, timeout=30).json()
    fixed = next((r["id"] for r in runs if re.search(r"-buy-v2-", r["id"]) and r.get("status") == "done"), None)

    OUT.mkdir(exist_ok=True)
    tmp = OUT / "_tmp"
    state = {"origins": [{"origin": args.web, "localStorage": [
        {"name": "pp.session", "value": session["token"]}, {"name": "pp.workspace", "value": workspace}]}]}
    size = {"width": 1280, "height": 800}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed, slow_mo=150)
        context = browser.new_context(viewport=size, record_video_dir=str(tmp), record_video_size=size,
                                      storage_state=state)
        page = context.new_page()
        page.set_default_timeout(30_000)

        def caption(text, hold=2.5):
            page.evaluate(CAPTION, text)
            page.wait_for_timeout(int(hold * 1000))

        def visit(path, text, hold=3):
            page.goto(args.web + path)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1200)  # "Loading…" appears only after a short delay
            expect(page.locator("main")).not_to_contain_text("Loading…", timeout=60_000)
            caption(text, hold)

        def scroll(steps=4, pause=900):
            for _ in range(steps):
                page.mouse.wheel(0, 450)
                page.wait_for_timeout(pause)
            page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
            page.wait_for_timeout(600)

        def section(name, fn):
            try:
                fn()
            except Exception as e:  # one broken section must not end the recording
                print(f"section '{name}' skipped: {e}")

        visit("/", "PersonaPilot: digital twins test a web app the way different people would", 4)

        if args.run:
            run_id = args.run
        else:
            visit(f"/runs/new?project={project}", "New run: the checkout journey on the shop with planted problems (v1)", 3)
            page.get_by_label("Demo shop version").select_option("v1")
            caption("A real LLM decides every action from the screenshot", 3)
            page.get_by_text(re.compile(r"Participants \(\d+ selected")).scroll_into_view_if_needed()
            caption("Three twins: a first-time buyer, a low-vision user and an impatient shopper", 4)
            page.get_by_role("button", name="Start run", exact=True).click()
            page.wait_for_url(re.compile(r"/runs/\d{8}-"))
            run_id = page.url.rsplit("/", 1)[1]
            caption("The run is live: each twin browses the shop in a real browser", 4)
            started = time.time()
            done = page.get_by_role("link", name="Review findings")
            while not done.is_visible():
                if time.time() - started > 900:
                    raise SystemExit(f"run {run_id} did not finish within 15 minutes")
                caption(f"Running… {int(time.time() - started)} s", 0)
                page.mouse.wheel(0, 300)
                page.wait_for_timeout(5000)
                page.mouse.wheel(0, -300)
                page.wait_for_timeout(5000)
            caption(f"Finished in {int(time.time() - started)} s", 3)

        def overview():
            visit(f"/runs/{run_id}", "Run overview: outcome per twin, steps and findings", 3)
            scroll(3)
            page.get_by_role("button", name="View report").click()
            caption("Prioritized report with severity and suggested fixes", 3)
            page.locator("pre.report").scroll_into_view_if_needed()
            scroll(4)

        def replay():
            visit(f"/runs/{run_id}/replay", "Step-by-step replay with the screenshot each twin saw", 3)
            tabs = page.get_by_role("group", name="Participant").get_by_role("button")
            for i in range(min(tabs.count(), 3)):
                tabs.nth(i).click()
                caption(f"Replay: {tabs.nth(i).inner_text().splitlines()[0]}", 2)
                page.get_by_role("list", name="Timeline").get_by_role("button").first.click()
                for _ in range(4):
                    page.keyboard.press("ArrowRight")
                    page.wait_for_timeout(1300)
            scroll(3)

        def findings():
            visit(f"/runs/{run_id}/findings", "Findings: usability and accessibility problems, each with evidence", 3)
            scroll(4)
            card = page.locator("section.card", has=page.get_by_role("button", name="Accept", exact=True)).first
            card.scroll_into_view_if_needed()
            caption("A human reviewer accepts or rejects each finding", 2)
            card.get_by_label(re.compile("Review comment")).fill("Reproduced in the replay")
            card.get_by_role("button", name="Accept", exact=True).click()
            expect(card.locator(".badge", has_text="accepted")).to_be_visible()
            caption("Accepted findings become the twins' validated history", 3)

        def compare():
            if not fixed:
                return
            visit(f"/compare?a={run_id}&b={fixed}", "Before and after: flawed shop (v1) against the fixed shop (v2)", 4)
            scroll(3)

        def analytics():
            visit("/analytics?version=v1", "Abandonment heatmap: where twins gave up", 3)
            page.get_by_role("heading", name="Abandonment heatmap").scroll_into_view_if_needed()
            page.wait_for_timeout(3000)

        for name, fn in (("overview", overview), ("replay", replay), ("findings", findings), ("compare", compare),
                         ("analytics", analytics)):
            section(name, fn)
        section("end", lambda: visit("/", "PersonaPilot: find UX problems before real users do", 4))

        video = page.video
        context.close()
        browser.close()
        target = OUT / f"demo-{time.strftime('%Y%m%d-%H%M')}-{run_id}.webm"
        shutil.move(video.path(), target)
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"run {run_id}\nvideo {target.resolve()}")


if __name__ == "__main__":
    main()
