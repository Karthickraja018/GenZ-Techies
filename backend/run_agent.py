"""Run a journey from the command line (no API server needed). Results go to runs/<run_id>/.

Usage (from backend/):
  python run_agent.py --journey buy
  python run_agent.py --journey register --personas first_time,impatient
Needs an LLM API key: GEMINI_API_KEY, GROQ_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY or OPENROUTER_API_KEY
(environment or backend/.env), or one added in the app.
"""
import argparse
import asyncio
import functools
import http.server
import json
import logging
import secrets
import threading
import time
import urllib.parse

from app import config, demo_api, llm_keys
from app.llm import Gateway
from app.pipeline import execute_run
from app.runs import UnknownTwin, snapshot_twins
from app.store import make_store


class _Quiet(http.server.SimpleHTTPRequestHandler):
    """Static demo shop plus its order endpoint (app/demo_api.py), like the API server provides."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/demo-api/orders"):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            return self._json(demo_api.BOOK.count(query.get("session", [""])[0]))
        return super().do_GET()

    def do_POST(self):
        if not self.path.startswith("/demo-api/orders"):
            return self.send_error(404)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            body = {}
        reply, delay = demo_api.handle_post(self.headers.get("X-PP-Session", ""), body if isinstance(body, dict) else {})
        time.sleep(delay)
        self._json(reply)

    def _json(self, data):
        raw = json.dumps(data).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except ConnectionError:  # the browser navigated away before the slow reply: normal for this demo
            pass


def serve_shop(folder=config.SHOP) -> str:
    """Serve demo-shop/ (or another build of it) on a free local port for the duration of the process."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--journey", choices=list(config.journeys()), default="buy")
    ap.add_argument("--personas", default="all")
    ap.add_argument("--twins", help="comma-separated digital twin ids (replaces --personas)")
    ap.add_argument("--no-history", action="store_true", help="with --twins: ignore behavioural history")
    ap.add_argument("--version", default="v1")
    args = ap.parse_args()
    config.load_env()
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    library = config.personas()
    ids = list(library) if args.personas == "all" else args.personas.split(",")
    if args.twins:
        ids = args.twins.split(",")
    elif unknown := [i for i in ids if i not in library]:
        ap.error(f"unknown personas: {', '.join(unknown)}")

    try:
        store, gateway = make_store(), Gateway.from_config()
    except RuntimeError as e:
        ap.error(str(e))
    llm = await llm_keys.gateway_for(store, gateway, "default")
    if not (llm.available("decide") and llm.available("analyse")):
        ap.error("no LLM API key: set a provider key such as GEMINI_API_KEY, or add one under AI providers")
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{args.journey}-{args.version}-{secrets.token_hex(2)}"
    # created as "running" so a server sharing this store does not claim it
    run = {"id": run_id, "status": "running", "summary": [], "finding_count": None, "error": None,
           "created_at": time.time(), "claimed_by": "cli", "heartbeat_at": time.time(), "finished_at": None,
           "request": {"journey": args.journey, "personas": ids, "version": args.version}}
    if args.twins:
        try:
            snapshots = await snapshot_twins(store, ids, args.journey, not args.no_history)
        except UnknownTwin as e:
            ap.error(str(e))
        run["request"].update(twins=ids, use_history=not args.no_history, twin_snapshots=snapshots)
    await store.create_run(run)
    await execute_run(store, run, gateway, f"{serve_shop()}/{args.version}")

    done = await store.get_run(run_id)
    print(f"\n{run_id}: {done['status']} {done['error'] or ''}")
    for s in done["summary"]:
        print(" ", s)
    report = await store.get_report(run_id)
    if report:
        print(f"{report['total_findings']} findings ({', '.join(report['models'])})")
        for warning in report["warnings"]:
            print("  warning:", warning)
        for x in report["findings"][:10]:
            print(f"  {x['id']} {x['priority']:>5} {x['priority_band']:<8} {x['title']}")
    await gateway.aclose()
    await store.close()
    raise SystemExit(0 if done["status"] == "done" else 1)


if __name__ == "__main__":
    asyncio.run(main())
