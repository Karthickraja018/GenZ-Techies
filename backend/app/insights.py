"""Dashboard and analytics: read-only summaries computed from stored records. Nothing here is estimated.

Outcome rules used everywhere: `completed`, `abandoned` and `blocked` are persona results; `error` is our
failure and is excluded from completion rates and the abandonment heatmap.
"""
import asyncio
import logging
from collections import Counter

from . import config, findings
from .behaviour.observations import page_of
from .store import Store, StoreError

log = logging.getLogger("insights")

MAX_RUNS = 1000
FINDING_RUNS = 25   # findings are read from this many of the newest finished runs
HEATMAP_RUNS = 50
RUN_STATUSES = ("queued", "running", "analyzing", "done", "failed", "cancelled")
OUTCOMES = ("completed", "abandoned", "blocked", "error")
BANDS = ("critical", "high", "medium", "low")
REVIEW_STATES = ("pending", "accepted", "rejected")
RUN_ENDINGS = {"done": "finished", "failed": "failed", "cancelled": "cancelled"}


def _ws(record: dict) -> str:
    return record.get("workspace_id") or "default"


async def _runs(store: Store, workspace_id: str, project_id: str | None) -> list[dict]:
    return await store.list_runs(MAX_RUNS, workspace_id=workspace_id, project_id=project_id)


async def _reports(store: Store, runs: list[dict]) -> list[tuple[dict, dict]]:
    """(run, report with current reviews) for the newest finished runs."""
    done = [r for r in runs if r["status"] == "done"][:FINDING_RUNS]

    async def one(run):
        report, reviews = await asyncio.gather(store.get_report(run["id"]), store.get_reviews(run["id"]))
        return (run, findings.apply_reviews(report, reviews)) if report else None

    return [x for x in await asyncio.gather(*(one(r) for r in done)) if x]


def _count(keys: tuple, values) -> dict:
    found = Counter(values)
    return {k: found[k] for k in keys}


async def _twin_activity(store: Store, workspace_id: str, run_ids: set | None) -> dict:
    """Twin counts, observations waiting for review, accepted highlights and version events."""
    twins = [t for t in await store.list_twins() if _ws(t) == workspace_id]

    async def one(twin):
        return twin, await store.list_observations(twin["id"]), await store.get_twin_versions(twin["id"])

    pending, highlights, events = [], [], []
    for twin, observations, versions in await asyncio.gather(*(one(t) for t in twins)):
        name = twin["profile"]["name"]
        for o in observations:
            if run_ids is not None and o["run_id"] not in run_ids:
                continue
            brief = {k: o[k] for k in ("id", "twin_id", "run_id", "observation_type", "pattern", "kind", "page",
                                       "element", "confidence", "created_at")}
            if o["validation_status"] == "pending":
                pending.append({**brief, "twin_name": name})
            elif o["validation_status"] == "accepted":
                highlights.append({**brief, "twin_name": name})
        if run_ids is None:  # versions belong to a twin, not to a project
            events += [{"type": "twin_version", "at": v["created_at"], "twin_id": twin["id"],
                        "label": f"{name}: version {v['version']} ({v['change_reason']})"}
                       for v in versions if v["version"] > 1 or twin["source"] != "preset"]
    newest = lambda o: -o["created_at"]
    return {"count": len(twins), "pending": sorted(pending, key=newest),
            "highlights": sorted(highlights, key=newest)[:6], "events": events}


async def dashboard(store: Store, workspace_id: str = "default", project_id: str | None = None) -> dict:
    warnings = []
    runs = await _runs(store, workspace_id, project_id)

    async def optional(what, warning):
        try:
            return await what
        except StoreError as e:
            log.warning("%s", e)
            warnings.append(warning)

    reports, stored, twins = await asyncio.gather(
        _reports(store, runs),
        optional(store.list_records("project"),
                 "Projects could not be read. Check that migration 003_records.sql has been applied."),
        optional(_twin_activity(store, workspace_id, {r["id"] for r in runs} if project_id else None),
                 "Digital twins could not be read. Check that migration 002 has been applied."))
    all_findings = [(run, f) for run, report in reports for f in report["findings"]]
    waiting = sorted((x for x in all_findings if x[1]["review_status"] == "pending"),
                     key=lambda x: (-x[1]["priority"], x[0]["id"], x[1]["id"]))

    records = [p for p in stored or [] if _ws(p) == workspace_id]
    names = {p["id"]: p["name"] for p in records}
    projects = None if stored is None else {"active": sum(not p["archived"] for p in records),
                                            "archived": sum(p["archived"] for p in records)}

    activity = []
    for r in runs[:30]:
        what = f"{r['request']['journey']} on {r['request']['version']}"
        activity.append({"type": "run_queued", "at": r["created_at"], "run_id": r["id"], "label": f"Run queued: {what}"})
        if r.get("finished_at"):
            activity.append({"type": f"run_{r['status']}", "at": r["finished_at"], "run_id": r["id"],
                             "label": f"Run {RUN_ENDINGS.get(r['status'], r['status'])}: {what}"})
    for run, f in all_findings:
        activity += [{"type": "review", "at": h["at"], "run_id": run["id"], "finding_id": f["id"],
                      "label": f"{h['reviewer']} marked '{f['title']}' {h['status']}"} for h in f["review_history"]]
    activity += [{"type": "project_created", "at": p["created_at"], "project_id": p["id"],
                  "label": f"Project created: {p['name']}"} for p in records if not project_id or p["id"] == project_id]
    activity += twins["events"] if twins else []

    return {
        "projects": projects,
        "twins": twins["count"] if twins else None,
        "runs": {"total": len(runs), "by_status": _count(RUN_STATUSES, (r["status"] for r in runs)),
                 "persona_outcomes": _count(OUTCOMES, (s["outcome"] for r in runs for s in r["summary"]))},
        "findings": {"runs_counted": len(reports), "total": len(all_findings),
                     "by_band": _count(BANDS, (f["priority_band"] for _, f in all_findings)),
                     "by_review": _count(REVIEW_STATES, (f["review_status"] for _, f in all_findings))},
        "pending_findings": [{"run_id": run["id"], **{k: f[k] for k in
                              ("id", "title", "severity", "priority", "priority_band", "page")}}
                             for run, f in waiting[:8]],
        "pending_observations": {"total": len(twins["pending"]), "items": twins["pending"][:8]} if twins else None,
        "highlights": twins["highlights"] if twins else [],
        "recent_runs": [{"run_id": r["id"], "status": r["status"], "created_at": r["created_at"],
                         "journey": r["request"]["journey"], "version": r["request"]["version"],
                         "journey_name": (r["request"].get("journey_snapshot") or {}).get("name"),
                         "project_id": r["request"].get("project_id"),
                         "project_name": names.get(r["request"].get("project_id")),
                         "outcomes": _count(OUTCOMES, (s["outcome"] for s in r["summary"])),
                         "finding_count": r["finding_count"]} for r in runs[:8]],
        "activity": sorted(activity, key=lambda a: -a["at"])[:15],
        "scope": f"Findings and reviews cover the {FINDING_RUNS} newest finished runs.",
        "warnings": warnings,
    }


def _heatmap(journey_id: str, journey: dict, persona_runs: list[tuple[dict, dict]]) -> dict:
    """Where simulated personas stopped. A page nobody reached is not listed, so it never reads as zero."""
    eligible = [(run, p) for run, p in persona_runs if p["outcome"] != "error" and p["events"]]
    reached, stopped = Counter(), {}
    for run, p in eligible:
        reached.update({page_of(e["url"]) for e in p["events"]})
        if p["outcome"] in ("abandoned", "blocked"):
            last = p["events"][-1]
            stopped.setdefault(page_of(last["url"]), []).append(
                {"run_id": run["id"], "persona": p["persona"], "outcome": p["outcome"], "reason": p["reason"],
                 "step": last["step"]})
    path = journey.get("direct_path", [])
    order = sorted(reached, key=lambda page: (path.index(page) if page in path else len(path), page))
    bases = sorted({b for b in (_base_url_of(run) for run, _ in persona_runs) if b})
    return {"journey": journey_id, "name": journey["name"], "base_urls": bases,
            "eligible_persona_runs": len(eligible),
            "stopped": sum(len(v) for v in stopped.values()),
            "pages": [{"page": page, "reached": reached[page], "stopped": len(stopped.get(page, [])),
                       "rate": round(len(stopped.get(page, [])) / reached[page], 4),
                       "contributors": stopped.get(page, [])} for page in order]}


def _application_of(run: dict) -> str | None:
    request = run.get("request") or {}
    return (request.get("journey_snapshot") or {}).get("application_id") or request.get("application_id")


def _base_url_of(run: dict) -> str | None:
    target = (run.get("request") or {}).get("target") or {}
    return target.get("base_url") if isinstance(target, dict) else None


async def analytics(store: Store, workspace_id: str = "default", project_id: str | None = None,
                    journey: str | None = None,
                    version: str | None = None, persona: str | None = None,
                    application_id: str | None = None) -> dict:
    wanted = {"journey": journey, "version": version}
    finished = [r for r in await _runs(store, workspace_id, project_id) if r["status"] == "done"]
    runs = [r for r in finished if all(not v or r["request"].get(k) == v for k, v in wanted.items())]
    if application_id:
        runs = [r for r in runs if _application_of(r) == application_id]
    runs = runs[:HEATMAP_RUNS]
    loaded = await asyncio.gather(*(store.get_persona_runs(r["id"]) for r in runs))
    every = [(run, p) for run, group in zip(runs, loaded) for p in group if p["outcome"]]
    chosen = [(run, p) for run, p in every if not persona or p["persona"] == persona]

    by_persona = []
    for pid in sorted({p["persona"] for _, p in chosen}):
        mine = [p for _, p in chosen if p["persona"] == pid]
        counts = _count(OUTCOMES, (p["outcome"] for p in mine))
        eligible = len(mine) - counts["error"]
        completed = [p for p in mine if p["outcome"] == "completed"]
        by_persona.append({
            "persona": pid, "runs": len(mine), **counts, "eligible": eligible,
            "completion_rate": round(counts["completed"] / eligible, 4) if eligible else None,
            "avg_steps_completed": round(sum(p["steps"] for p in completed) / len(completed), 1) if completed else None,
            "avg_duration_s_completed": round(sum(p["duration_s"] for p in completed) / len(completed), 1)
            if completed else None,
        })

    reports = await _reports(store, runs)
    shown = [f for _, report in reports for f in report["findings"] if not persona or persona in f["personas"]]
    library = dict(config.journeys())
    for run in runs:  # custom journeys: the definition each run used
        snap = run["request"].get("journey_snapshot")
        if snap and snap["id"] not in library:
            library[snap["id"]] = snap
    heatmaps = [_heatmap(j, library[j], [x for x in chosen if x[0]["request"]["journey"] == j])
                for j in sorted({run["request"]["journey"] for run, _ in chosen} & set(library))]
    totals = _count(OUTCOMES, (p["outcome"] for _, p in chosen))
    eligible = len(chosen) - totals["error"]
    return {
        "filters": {**wanted, "project_id": project_id, "persona": persona, "application_id": application_id},
        "versions": sorted({r["request"]["version"] for r in finished}),  # what the version filter can offer
        "runs_counted": len(runs), "persona_runs": len(chosen), "personas": sorted({p["persona"] for _, p in every}),
        "outcomes": totals, "eligible": eligible,
        "completion_rate": round(totals["completed"] / eligible, 4) if eligible else None,
        "by_persona": by_persona,
        "findings": {"runs_counted": len(reports), "total": len(shown),
                     "by_band": _count(BANDS, (f["priority_band"] for f in shown)),
                     "by_category": dict(sorted(Counter(f["category"] for f in shown).items())),
                     "by_review": _count(REVIEW_STATES, (f["review_status"] for f in shown))},
        "heatmaps": heatmaps,
        "definitions": {
            "completion_rate": "completed persona runs / persona runs that did not end in our own error",
            "heatmap": "abandoned or blocked persona runs by the last page recorded, out of those that reached it",
        },
        "note": f"Based on {len(runs)} finished run(s), the {HEATMAP_RUNS} newest at most.",
        "source": "Results come from automated participants.",
    }
