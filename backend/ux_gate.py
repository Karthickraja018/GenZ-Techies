"""UX release gate from the command line: run one journey on two builds of the demo shop and compare them.

Usage (from backend/):
  python ux_gate.py --baseline <folder> --candidate ../demo-shop/v2
  python ux_gate.py --baseline <folder> --candidate ../demo-shop/v2 --journey register --block

Each folder holds one build of the shop (an index.html and the pages next to it). The comment, the screenshots and
both runs are written to --out. Needs an LLM API key, like run_agent.py; no API server and no database.

Exit code: 0 passed. With --block, 1 failed and 2 inconclusive; without it both exit 0. A setup error always exits 2.
See app/gate.py for the rules.
"""
import argparse
import asyncio
import logging
import secrets
import time
from pathlib import Path

from app import config, gate, llm_keys
from app.llm import Gateway
from app.pipeline import execute_run
from app.store import LocalStore
from run_agent import serve_shop

EXIT = {"pass": 0, "fail": 1, "inconclusive": 2}


async def _run(store, gateway, project: str, label: str, folder: Path, journey: str, personas: list[str]) -> dict:
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{journey}-{label}-{secrets.token_hex(2)}"
    # The shared project is what lets the second analysis name a problem of the first one as the same problem.
    run = {"id": run_id, "status": "running", "summary": [], "finding_count": None, "error": None,
           "created_at": time.time(), "claimed_by": "ux-gate", "heartbeat_at": time.time(), "finished_at": None,
           "request": {"journey": journey, "personas": personas, "version": label, "project_id": project}}
    await store.create_run(run)
    await execute_run(store, run, gateway, serve_shop(folder))
    return await store.get_run(run_id)


async def _screenshots(store, run: dict, result: dict, out: Path) -> dict[str, str]:
    """One image for each new problem and for each participant who no longer finishes."""
    wanted = {}  # finding or participant id -> (participant, screenshot name)
    for f in result["new_findings"]:
        if shot := next((e["screenshot"] for e in f["evidence"] if e.get("screenshot")), None):
            wanted[f["id"]] = tuple(shot.split("/", 1))
    for p in await store.get_persona_runs(run["id"]):
        if p["persona"] in result["regressed"] and p["events"]:
            last = p["events"][-1]
            if name := last.get("screenshot_after") or last.get("screenshot"):
                wanted[p["persona"]] = (p["persona"], name)
    saved = {}
    for ident, (persona, name) in wanted.items():
        if data := await store.get_screenshot(run["id"], persona, name):
            path = out / "evidence" / f"{ident}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            saved[ident] = f"evidence/{path.name}"
    return saved


async def check(store, gateway, baseline: Path, candidate: Path, journey: str, personas: list[str], out: Path,
                blocking: bool) -> tuple[dict, str]:
    """(verdict, comment). The same participants walk both builds, the baseline first."""
    project = f"gate-{secrets.token_hex(4)}"
    base = await _run(store, gateway, project, "baseline", baseline, journey, personas)
    new = await _run(store, gateway, project, "candidate", candidate, journey, personas)
    result = gate.judge(base, await store.get_report(base["id"]), new, await store.get_report(new["id"]))
    shots = await _screenshots(store, new, result, out)
    names = {pid: p["name"] for pid, p in config.personas().items()}
    return result, gate.render(result, config.journeys()[journey], names, shots, blocking)


async def main() -> int:
    ap = argparse.ArgumentParser(description="Fail a change that makes a journey harder to finish.")
    ap.add_argument("--baseline", type=Path, required=True, help="folder with the build that is live now")
    ap.add_argument("--candidate", type=Path, required=True, help="folder with the changed build")
    ap.add_argument("--journey", choices=list(config.journeys()), default="buy")
    ap.add_argument("--personas", default="all")
    ap.add_argument("--out", type=Path, default=Path("gate-out"))
    ap.add_argument("--block", action="store_true", help="exit with an error when the gate does not pass")
    args = ap.parse_args()
    config.load_env()
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    library = config.personas()
    personas = list(library) if args.personas == "all" else args.personas.split(",")
    if unknown := [p for p in personas if p not in library]:
        ap.error(f"unknown personas: {', '.join(unknown)}")
    start = config.journeys()[args.journey]["start_path"]
    for folder in (args.baseline, args.candidate):
        if not (folder / start).is_file():
            ap.error(f"{folder} has no {start}")

    store, gateway = LocalStore(args.out / "runs"), Gateway.from_config()  # never the shared database or its queue
    llm = await llm_keys.gateway_for(store, gateway, "default")
    if not (llm.available("decide") and llm.available("analyse")):
        ap.error("no LLM API key: set a provider key such as GEMINI_API_KEY")
    try:
        result, comment = await check(store, gateway, args.baseline.resolve(), args.candidate.resolve(), args.journey,
                                      personas, args.out, args.block)
    finally:
        await gateway.aclose()
        await store.close()
    (args.out / "comment.md").write_text(comment, encoding="utf-8")
    print(comment)
    return EXIT[result["verdict"]] if args.block else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
