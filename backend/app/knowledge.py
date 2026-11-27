"""Human tester knowledge: notes, known issues, handoffs, briefings before a run, and continuity after it.

Knowledge items are records of kind "knowledge", scoped to a workspace and (usually) a project. Earlier
reviews are read from earlier runs' reports, never copied. Nothing is suppressed: a match only links new
evidence and adds context for the reviewer.
"""
import asyncio
import logging
import re
import time

from . import findings
from .findings.engine import finding_key

log = logging.getLogger("knowledge")

ITEM_TYPES = ("tester_note", "known_issue", "fix_note", "handoff", "verification")
ISSUE_STATES = ("open", "in_progress", "fixed", "verified", "wont_fix")
NOTE_STATES = ("active", "archived")
MAX_BRIEFING_ITEMS = 10
MAX_BRIEFING_CHARS = 1800
PREVIOUS_RUNS = 10
SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, None: 4}
HEADER = ("PRIOR KNOWLEDGE from human testers and earlier sessions of this project. It may be out of date: "
          "check the current screen. Never skip a step or give up because of it; a known issue may be fixed now.")


def in_scope(item: dict, workspace_id: str, project_id: str | None, application_id: str | None = None,
             journey_id: str | None = None) -> bool:
    """A note for one project, application or journey is never used for another (HUMAN-13)."""
    if item.get("workspace_id") != workspace_id or item.get("project_id") != project_id:
        return False
    if application_id and item.get("application_id") and item["application_id"] != application_id:
        return False
    if journey_id and item.get("journey_id") and item["journey_id"] != journey_id:
        return False
    return True


async def items(store, workspace_id: str, project_id: str | None, **scope) -> list[dict]:
    return [i for i in await store.list_records("knowledge") if in_scope(i, workspace_id, project_id, **scope)]


async def earlier_findings(store, workspace_id: str, project_id: str, journey_id: str | None = None,
                           before: float | None = None, limit: int = PREVIOUS_RUNS) -> list[tuple[dict, dict]]:
    """(run, finding with its review state) from earlier finished runs of the project."""
    runs = [r for r in await store.list_runs(1000) if r["status"] == "done"
            and (r["request"].get("workspace_id") or "default") == workspace_id
            and r["request"].get("project_id") == project_id
            and (not journey_id or r["request"]["journey"] == journey_id)
            and (before is None or r["created_at"] < before)][:limit]
    async def one(run):
        report, reviews = await asyncio.gather(store.get_report(run["id"]), store.get_reviews(run["id"]))
        return [(run, f) for f in findings.apply_reviews(report, reviews)["findings"]] if report else []

    return [pair for group in await asyncio.gather(*(one(r) for r in runs)) for pair in group]


def _line(kind: str, text: str) -> str:
    return f"- [{kind}] {' '.join(text.split())[:240]}"


async def briefing(store, workspace_id: str, project_id: str | None, application_id: str | None,
                   journey_id: str) -> dict:
    """Bounded, source-linked context for the agent before a run (HUMAN-06, HUMAN-15). Never raises."""
    if not project_id:
        return {"status": "no_project", "items": [], "text": ""}
    try:
        known = await items(store, workspace_id, project_id, application_id=application_id, journey_id=journey_id)
        previous = await earlier_findings(store, workspace_id, project_id, journey_id)
    except Exception as e:
        log.warning("briefing unavailable: %s", e)
        return {"status": "unavailable", "items": [], "text": ""}
    candidates = []
    for item in known:
        if item["status"] in ("archived", "superseded"):
            continue
        if item["item_type"] == "handoff":
            rank = 0
        elif item["item_type"] == "known_issue" and item["status"] != "verified":
            rank = 1 + SEVERITY_RANK.get(item.get("severity"), 4) / 10
        elif item["item_type"] in ("tester_note", "fix_note"):
            rank = 3
        else:
            continue
        label = item["item_type"].replace("_", " ")
        if item["item_type"] == "known_issue":
            label += f", {item['status']}" + (f", version {item['app_version']}" if item.get("app_version") else "")
        candidates.append((rank, -item["updated_at"], {
            "source_type": item["source_type"], "kind": item["item_type"], "id": item["id"], "title": item["title"],
            "status": item["status"], "text": _line(label, f"{item['title']}: {item['content']}")}))
    seen = set()
    for run, f in previous:
        if f["review_status"] != "rejected" or f["key"] in seen:
            continue
        seen.add(f["key"])
        reason = f.get("review_comment") or "no reason given"
        candidates.append((2, -run["created_at"], {
            "source_type": "reviewer_decision", "kind": "rejected_finding", "id": f"{run['id']}/{f['id']}",
            "title": f["title"], "status": "rejected", "run_id": run["id"], "finding_id": f["id"],
            "text": _line(f"rejected finding, version {run['request']['version']}",
                          f"{f['title']}. Reviewer: {reason}")}))
    chosen, used = [], len(HEADER)
    for _, _, entry in sorted(candidates, key=lambda c: (c[0], c[1])):
        if len(chosen) >= MAX_BRIEFING_ITEMS or used + len(entry["text"]) > MAX_BRIEFING_CHARS:
            break
        chosen.append(entry)
        used += len(entry["text"]) + 1
    text = HEADER + "\n" + "\n".join(e["text"] for e in chosen) if chosen else ""
    return {"status": "applied" if chosen else "none", "items": chosen, "text": text, "chars": len(text),
            "candidates": len(candidates)}


def prompt_block(brief: dict | None) -> str:
    return brief["text"] + "\n\n" if brief and brief.get("text") else ""


WORDS = re.compile(r"[a-z0-9]{3,}")


def _similar(a: str, b: str) -> float:
    x, y = set(WORDS.findall(a.lower())), set(WORDS.findall(b.lower()))
    return len(x & y) / len(x | y) if x and y else 0.0


async def link_findings(store, run: dict, report: dict) -> dict:
    """After a project run: link findings to known issues and earlier rejections (HUMAN-07, 08, 09)."""
    req = run["request"]
    workspace_id, project_id = req.get("workspace_id") or "default", req.get("project_id")
    if not project_id:
        return {"linked": 0}
    version = req["version"]
    issues = [i for i in await items(store, workspace_id, project_id, application_id=req.get("application_id"))
              if i["item_type"] == "known_issue"]
    rejected = {}
    for prev_run, f in await earlier_findings(store, workspace_id, project_id, req["journey"], before=run["created_at"]):
        if f["review_status"] == "rejected" and f["key"] not in rejected:
            rejected[f["key"]] = {"run_id": prev_run["id"], "finding_id": f["id"], "reason": f.get("review_comment", ""),
                                  "version": prev_run["request"]["version"],
                                  "same_version": prev_run["request"]["version"] == version}
    now, linked, touched = time.time(), 0, {}
    for f in report["findings"]:
        f.setdefault("key", finding_key(f))
        if f["key"] in rejected:
            f["previously_rejected"] = rejected[f["key"]]
        exact = next((i for i in issues if i.get("finding_key") == f["key"]), None)
        match, confidence, basis = exact, 0.9, "same rule, page and element"
        if not exact:
            scored = [(_similar(f["title"], f"{i['title']} {i['content']}"), i) for i in issues
                      if not i.get("finding_key") and (not i.get("page") or i["page"] == f["page"])]
            best = max(scored, key=lambda s: s[0], default=(0, None))
            if best[0] >= 0.35:
                match, confidence, basis = best[1], round(best[0], 2), "similar wording on the same page; review"
        if not match:
            continue
        linked += 1
        f["known_issue"] = {"id": match["id"], "title": match["title"], "status": match["status"],
                            "confidence": confidence, "basis": basis}
        if match["status"] in ("fixed", "verified"):
            f["known_issue"]["note"] = (f"Marked {match['status']} but observed again on version {version}: "
                                        "re-evaluate (possible regression).")
        issue = touched.setdefault(match["id"], match)
        issue.setdefault("evidence", []).append({"run_id": run["id"], "finding_id": f["id"], "version": version,
                                                 "at": now, "confidence": confidence})
    keys_now = {f["key"] for f in report["findings"]}
    for issue in issues:  # issues that did not appear: a candidate for verification, never automatic
        if issue.get("finding_key") and issue["finding_key"] not in keys_now and issue["status"] in ("fixed", "open",
                                                                                                    "in_progress"):
            issue = touched.setdefault(issue["id"], issue)
            issue.setdefault("absent_in", []).append({"run_id": run["id"], "version": version, "at": now})
    for issue in touched.values():
        issue["evidence"] = issue.get("evidence", [])[-30:]
        issue["absent_in"] = issue.get("absent_in", [])[-30:]
        await store.save_record("knowledge", {**issue, "updated_at": now})
    return {"linked": linked, "issues_updated": len(touched)}
