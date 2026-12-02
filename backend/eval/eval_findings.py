"""Score LLM findings against the problems planted in the demo shop (demo-shop/planted_issues.json).

Usage, from backend/ (needs an LLM key; uses a throwaway local store unless --runs-dir is given):
  python eval/eval_findings.py --live                       # run v1 and v2 of the buy journey, then score both
  python eval/eval_findings.py --live --repeat 3 --out eval/results.json   # three times, with a summary per version
  python eval/eval_findings.py --live --personas first_time,low_vision --journey register
  python eval/eval_findings.py --runs-dir runs --run <id> [--run <id>] [--reanalyse]

For each run it prints: recall (planted problems on the visited pages that some finding matches), the share of
findings that match a planted problem (a lower bound on precision: real problems that were not planted count as
misses), how repeatable the findings were, what the screenshot check did, and the tokens spent. Planted problems are
fixed in v2, so v2 findings are reported separately. A model decides which finding matches which planted problem;
treat the numbers as a guide for tuning prompts, not a benchmark.

With --repeat the whole measurement is done several times and each version gets a summary (mean, lowest and highest
recall; share of findings that match a planted problem; agreement; problems reported although v2 fixed them). Run it
again after every change of prompt or model and compare the summaries.
"""
import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from pydantic import BaseModel  # noqa: E402

PLANTED = json.loads((BACKEND.parent / "demo-shop" / "planted_issues.json").read_text(encoding="utf-8"))


class Match(BaseModel):
    finding_id: str
    planted_id: str | None = None


class Matches(BaseModel):
    matches: list[Match]


JUDGE = ("You compare UX findings with a list of known, deliberately planted problems. For every finding id give "
         "the id of the planted problem it describes (the same underlying problem, even if worded differently), or "
         'null. Reply with JSON only: {"matches":[{"finding_id":"F-001","planted_id":"P4"}]}')


def applicable(visited: set[str]) -> list[dict]:
    """Planted problems on pages the participants reached."""
    out = []
    for p in PLANTED:
        tokens = [re.sub(r"(\d+)?(-\d+)?(\.html)?$", "", t) for t in re.split(r"[/ ,]+", p["page"]) if t]
        if "all" in tokens or any(page.startswith(t) for t in tokens for page in visited):
            out.append(p)
    return out


async def score(store, gateway, run_id: str) -> dict:
    from app.behaviour.observations import page_of

    run, report = await store.get_run(run_id), await store.get_report(run_id)
    if not report:
        return {"run": run_id, "error": "no report"}
    visited = {page_of(e["url"]) for p in await store.get_persona_runs(run_id) for e in p["events"]}
    planted = applicable(visited)
    found = report["findings"]
    matches = {}
    if found and planted:
        items = {"planted": [{k: p[k] for k in ("id", "page", "issue")} for p in planted],
                 "findings": [{k: f[k] for k in ("id", "title", "page", "detail")} for f in found]}
        reply, _ = await gateway.complete("write", Matches, JUDGE, json.dumps(items), temperature=0.0)
        matches = {m.finding_id: m.planted_id for m in reply.matches if m.planted_id in {p["id"] for p in planted}}
    hit = set(matches.values())
    usage = await store.get_record("llm_usage", run_id) or {"sessions": []}
    agreement = [f["agreement"]["seen"] / f["agreement"]["of"] for f in found if f.get("agreement")]
    checks = [(f.get("verification") or {}).get("verdict", "not checked") for f in found]
    return {
        "run": run_id, "version": run["request"]["version"], "journey": run["request"]["journey"],
        "outcomes": [s["outcome"] for s in run["summary"]], "findings": len(found),
        "planted_on_visited_pages": len(planted), "planted_found": sorted(hit),
        "recall": round(len(hit) / len(planted), 2) if planted else None,
        "findings_matching_planted": round(len(matches) / len(found), 2) if found else None,
        "mean_agreement": round(sum(agreement) / len(agreement), 2) if agreement else None,
        "screenshot_check": {v: checks.count(v) for v in set(checks)} | {"dropped": len(report.get("discarded", []))},
        "without_screenshots": report.get("without_screenshots", []), "models": report.get("models", []),
        "tokens": sum(s["spent"] for s in usage["sessions"]),
        "calls": sum(s["calls"] for s in usage["sessions"]),
        "failed_calls": sum(s["failed"] for s in usage["sessions"]),
        "by_task": {k: v for s in usage["sessions"] for k, v in s["by_task"].items()},
    }


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def summarise(scores: list[dict]) -> dict:
    """Per application version: how the repeated measurements of recall, matching and agreement vary.

    v1 has the planted problems, so `recall` is how many of them were found. v2 has them fixed, so a finding that
    still matches one is a false alarm (`reported_although_fixed`); v2 recall is not a goal.
    """
    out: dict[str, dict] = {}
    for version in sorted({s["version"] for s in scores if "version" in s}):
        mine = [s for s in scores if s.get("version") == version]
        recalls = [s["recall"] for s in mine if s.get("recall") is not None]
        entry = {"runs": len(mine), "findings_mean": _mean([s["findings"] for s in mine]),
                 "findings_matching_planted_mean": _mean([s["findings_matching_planted"] for s in mine
                                                          if s.get("findings_matching_planted") is not None]),
                 "mean_agreement": _mean([s["mean_agreement"] for s in mine if s.get("mean_agreement") is not None]),
                 "tokens_mean": _mean([s["tokens"] for s in mine]),
                 "failed_calls_total": sum(s.get("failed_calls", 0) for s in mine)}
        if version == "v2":
            entry["reported_although_fixed_mean"] = _mean([len(s.get("planted_found", [])) for s in mine])
        else:
            entry.update(recall_mean=_mean(recalls), recall_min=min(recalls, default=None),
                         recall_max=max(recalls, default=None))
        out[version] = entry
    return out


async def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", action="store_true", help="run the journey on v1 and v2 first")
    ap.add_argument("--journey", default="buy")
    ap.add_argument("--personas", default="first_time,low_vision,impatient")
    ap.add_argument("--runs-dir", help="score runs in this local store instead of a new one")
    ap.add_argument("--run", action="append", default=[], help="run id to score (repeatable)")
    ap.add_argument("--reanalyse", action="store_true", help="write the findings again before scoring")
    ap.add_argument("--repeat", type=int, default=1, help="with --live: measure this many times")
    ap.add_argument("--out", help="also write the scores as JSON to this file")
    args = ap.parse_args()

    os.environ["SUPABASE_URL"] = os.environ["SUPABASE_KEY"] = ""  # never the shared database
    os.environ["RUNS_DIR"] = args.runs_dir or tempfile.mkdtemp(prefix="pp_eval_")
    from app import config, pipeline
    from app.llm import Gateway
    from app.store import make_store
    from run_agent import serve_shop

    config.load_env()
    os.environ["SUPABASE_URL"] = os.environ["SUPABASE_KEY"] = ""
    store, gateway = make_store(), Gateway.from_config()
    ids = list(args.run)
    if args.live:
        shop = serve_shop()
        for round_, version in [(n, v) for n in range(1, max(1, args.repeat) + 1) for v in ("v1", "v2")]:
            run = {"id": f"eval-{args.journey}-{version}-{int(time.time())}-{round_}", "status": "running", "summary": [],
                   "finding_count": None, "error": None, "created_at": time.time(), "claimed_by": "eval",
                   "heartbeat_at": time.time(), "finished_at": None,
                   "request": {"journey": args.journey, "personas": args.personas.split(","), "version": version}}
            await store.create_run(run)
            print(f"running {run['id']} ...", flush=True)
            await pipeline.execute_run(store, run, gateway, f"{shop}/{version}")
            ids.append(run["id"])
    elif args.reanalyse:
        for run_id in ids:
            await pipeline.reanalyse(store, await store.get_run(run_id), gateway)
    scores = [await score(store, gateway, run_id) for run_id in ids]
    for s in scores:
        print(json.dumps(s, indent=1))
    summary = summarise(scores)
    print("SUMMARY", json.dumps(summary, indent=1))
    if args.out:
        Path(args.out).write_text(json.dumps({"measured_at": time.strftime("%Y-%m-%d %H:%M"), "models": sorted(
            {m for s in scores for m in s.get("models", [])}), "summary": summary, "runs": scores}, indent=1),
            encoding="utf-8")
    await gateway.aclose()
    await store.close()


if __name__ == "__main__":
    asyncio.run(main())
