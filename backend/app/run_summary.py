"""One summary of a finished run, built only from stored records. The run page, the notification email and the fix
verification of a rerun all read this, so the numbers can never disagree. Nothing here calls a model."""
import asyncio
from collections import Counter

from . import findings
from .behaviour.observations import page_of
from .store import Store

BANDS = ("critical", "high", "medium", "low")
TOP = 3


def _rate(done: int, eligible: int) -> float | None:
    return round(done / eligible, 4) if eligible else None


def _persona_rows(summary: list[dict]) -> list[dict]:
    return [{"persona": s["persona"], "outcome": s["outcome"], "reason": s.get("reason") or "",
             "steps": s.get("steps"), "duration_s": s.get("duration_s")} for s in summary]


def _completion(summary: list[dict]) -> dict:
    eligible = [s for s in summary if s["outcome"] != "error"]
    done = sum(s["outcome"] == "completed" for s in eligible)
    return {"completed": done, "eligible": len(eligible), "errors": len(summary) - len(eligible),
            "rate": _rate(done, len(eligible))}


def _shown(report: dict | None) -> list[dict]:
    """Findings a reader should act on: the ones a reviewer has not rejected, most important first."""
    rows = [f for f in (report or {}).get("findings", []) if f.get("review_status") != "rejected"]
    return sorted(rows, key=lambda f: -f["priority"])


def verdict(name: str, completion: dict, bands: dict, previous: dict | None) -> str:
    """A plain sentence built from the numbers. A template on purpose: it cannot invent anything."""
    if not completion["eligible"]:
        return f"No participant finished a usable session of {name}, so there is no result to judge."
    rate = round(completion["rate"] * 100)
    text = (f"{completion['completed']} of {completion['eligible']} participants completed {name} ({rate}%).")
    urgent = bands["critical"] + bands["high"]
    if urgent:
        text += f" {urgent} critical or high priority problem{'s' if urgent != 1 else ''} found."
    elif sum(bands.values()):
        text += f" {sum(bands.values())} lower priority problem{'s' if sum(bands.values()) != 1 else ''} found."
    else:
        text += " No problems were reported."
    if previous and previous.get("completion_rate") is not None:
        change = round((completion["rate"] - previous["completion_rate"]) * 100)
        if change:
            text += f" Completion {'rose' if change > 0 else 'fell'} by {abs(change)} points since the previous run."
    return text


async def previous_run(store: Store, run: dict) -> dict | None:
    """The newest finished run of the same journey, workspace and project that started before this one."""
    req = run["request"]
    rows = await store.list_runs(200, workspace_id=req.get("workspace_id") or "default",
                                 project_id=req.get("project_id"), status="done")
    older = [r for r in rows if r["id"] != run["id"] and r["request"]["journey"] == req["journey"]
             and r["created_at"] < run["created_at"]]
    return max(older, key=lambda r: r["created_at"], default=None)


async def _stopped_pages(store: Store, run_id: str) -> list[dict]:
    pages: Counter = Counter()
    for p in await store.get_persona_runs(run_id):
        if p["outcome"] in ("abandoned", "blocked") and p.get("events"):
            pages[page_of(p["events"][-1]["url"])] += 1
    return [{"page": page, "stopped": n} for page, n in pages.most_common()]


async def _tokens(store: Store, run_id: str) -> int | None:
    record = await store.get_record("llm_usage", run_id)
    return sum(s.get("spent") or 0 for s in record["sessions"]) if record and record.get("sessions") else None


async def _report(store: Store, run_id: str) -> dict | None:
    report, reviews = await asyncio.gather(store.get_report(run_id), store.get_reviews(run_id))
    return findings.apply_reviews(report, reviews) if report else None


async def build(store: Store, run: dict) -> dict:
    req = run["request"]
    journey = req.get("journey_snapshot") or {}
    name = journey.get("name") or req["journey"]
    summary = run.get("summary") or []
    report = await _report(store, run["id"])
    shown = _shown(report)
    bands = {b: sum(f["priority_band"] == b for f in shown) for b in BANDS}
    completion = _completion(summary)

    before = await previous_run(store, run)
    previous = None
    if before:
        done = _completion(before.get("summary") or [])
        previous = {"run_id": before["id"], "version": before["request"]["version"],
                    "completion_rate": done["rate"], "finding_count": before.get("finding_count"),
                    "completion_change": (round(completion["rate"] - done["rate"], 4)
                                          if None not in (completion["rate"], done["rate"]) else None)}
    finished = run.get("finished_at")
    top = [{k: f[k] for k in ("id", "title", "page", "severity", "priority", "priority_band", "review_status")}
           for f in shown[:TOP]]
    return {
        "run_id": run["id"], "status": run["status"], "journey": req["journey"], "journey_name": name,
        "version": req["version"], "application": (req.get("target") or {}).get("application_name"),
        "base_url": (req.get("target") or {}).get("base_url"),
        "created_at": run["created_at"], "finished_at": finished,
        "duration_s": round(finished - run["created_at"]) if finished else None,
        "tokens": await _tokens(store, run["id"]),
        "completion": completion, "personas": _persona_rows(summary),
        "findings": {"total": len(shown), "by_band": bands, "top": top,
                     "pending_review": sum(f["review_status"] == "pending" for f in shown)},
        "stopped_pages": await _stopped_pages(store, run["id"]),
        "previous": previous,
        "rerun_of": req.get("rerun_of"),
        "verdict": (f"The run {run['status']}: {run.get('error') or 'no result'}."
                    if run["status"] in ("failed", "cancelled") else verdict(name, completion, bands, previous)),
        "note": "Results come from automated participants.",
    }


def verify_fixes(old: dict | None, new: dict | None) -> dict | None:
    """For each finding of the earlier run: fixed (not found again), still present, or new in the later run.
    Findings match by `key`, the same stable key the run comparison uses. A finding a reviewer rejected earlier is
    not a problem to fix and is left out."""
    if not old or not new:
        return None
    wanted = {f["key"]: f for f in old["findings"] if f.get("review_status") != "rejected"}
    now = {f["key"]: f for f in new["findings"] if f.get("review_status") != "rejected"}
    brief = lambda f: {k: f[k] for k in ("key", "id", "title", "page", "severity", "priority_band") if k in f}
    return {"fixed": [brief(f) for k, f in wanted.items() if k not in now],
            "still_present": [brief(f) for k, f in wanted.items() if k in now],
            "new": [brief(f) for k, f in now.items() if k not in wanted],
            "note": "Matched by finding key. Simulated sessions vary between runs, so a finding that does not "
                    "come back is evidence of a fix, not proof."}
