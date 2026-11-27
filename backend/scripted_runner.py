"""Step 2: scripted Playwright journeys that record an event + screenshot per step.

Usage: python scripted_runner.py [base_url]
Output: runs/<journey>/step_NN.png and runs/<journey>/events.json
This proves browser automation + evidence capture before the Gemini loop is added.
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8001"
OUT = Path(__file__).parent / "runs"

JOURNEYS = {
    "register": [
        ("goto", "register.html"),
        ("fill", "#n", "Test User"),
        ("fill", "#m", "test@example.com"),
        ("fill", "#pw", "Passw0rd!x"),
        ("click", "#go"),
    ],
    "buy": [
        ("goto", "index.html"),
        ("click", "a.btn >> nth=0"),
        ("click", "#add"),
        ("goto", "cart.html"),
        ("click", "text=Continue"),
        ("fill", "#a", "1 Main St"), ("fill", "#c", "Springfield"), ("fill", "#z", "12345"),
        ("click", "#go"),
        ("click", "text=Next"),
        ("click", "text=Next"),
        ("click", "#go"),
    ],
}


def run_journey(browser, name, steps):
    folder = OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    ctx = browser.new_context(viewport={"width": 1100, "height": 750})  # isolated context per run
    page = ctx.new_page()
    events = []
    for i, (action, *args) in enumerate(steps, 1):
        t0 = time.time()
        result = "ok"
        try:
            if action == "goto":
                page.goto(f"{BASE}/{args[0]}")
            elif action == "fill":
                page.fill(args[0], args[1], timeout=3000)
            elif action == "click":
                page.click(args[0], timeout=3000)
            page.wait_for_load_state("domcontentloaded")
        except Exception as e:  # a failed action is evidence, not a crash
            result = f"failed: {str(e).splitlines()[0]}"
        shot = folder / f"step_{i:02d}.png"
        page.screenshot(path=str(shot))
        events.append({
            "step": i, "action": action, "args": args, "url": page.url,
            "result": result, "ms": int((time.time() - t0) * 1000), "screenshot": shot.name,
        })
        print(f"[{name}] {i:02d} {action} {args} -> {result}")
    (folder / "events.json").write_text(json.dumps(events, indent=2))
    ctx.close()
    return events


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, steps in JOURNEYS.items():
            run_journey(browser, name, steps)
        browser.close()
