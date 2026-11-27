"""Run personas through a journey.

Usage:
  python run_agent.py --journey buy --decider mock
  python run_agent.py --journey register --decider gemini --personas first_time,impatient
Needs GEMINI_API_KEY (env var) for --decider gemini.
"""
import argparse
import json
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from agent.agent import run_persona
from agent.decider import GeminiDecider, MockDecider

HERE = Path(__file__).parent


def load_env():
    """Minimal .env loader (KEY=VALUE lines); real environment variables win."""
    f = HERE / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--journey", default="buy")
    ap.add_argument("--personas", default="all")
    ap.add_argument("--decider", choices=["mock", "gemini"], default="mock")
    ap.add_argument("--base-url", default="http://localhost:8001")
    ap.add_argument("--out-name", default=None, help="run folder name under runs/ (default: timestamp-journey)")
    args = ap.parse_args()
    load_env()

    personas = json.loads((HERE / "agent/personas.json").read_text())
    journeys = {j["id"]: j for j in json.loads((HERE / "agent/journeys.json").read_text())}
    if args.personas != "all":
        wanted = args.personas.split(",")
        personas = [p for p in personas if p["id"] in wanted]
    decider = GeminiDecider() if args.decider == "gemini" else MockDecider()

    run_id = time.strftime("%Y%m%d-%H%M%S")
    run_dir = HERE / "runs" / (args.out_name or f"{run_id}-{args.journey}")
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for persona in personas:
            print(f"== {persona['name']} / {args.journey}")
            results.append(run_persona(browser, persona, journeys[args.journey], decider, args.base_url,
                                       run_dir / persona["id"]))
        browser.close()

    summary = [{k: r[k] for k in ("persona", "outcome", "reason", "steps", "duration_s")} for r in results]
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print("\nSUMMARY"); [print(" ", s) for s in summary]
    print("Saved to", run_dir)


if __name__ == "__main__":
    main()
