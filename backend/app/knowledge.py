"""Human tester knowledge: notes, known issues, handoffs, briefings before a run, and continuity after it.

Knowledge items are records of kind "knowledge", scoped to a workspace and (usually) a project. Earlier
reviews are read from earlier runs' reports, never copied. Whether a new finding is the same problem as a known issue
or an earlier finding is judged by the model that wrote it (it reuses that issue's key). Nothing is suppressed: a
match only links new evidence and adds context for the reviewer.
"""
import asyncio
import logging
import secrets
import time

from .behaviour.observations import page_of
from . import findings

log = logging.getLogger("knowledge")

ITEM_TYPES = ("tester_note", "known_issue", "fix_note", "handoff", "verification")
ISSUE_STATES = ("open", "in_progress", "fixed", "verified", "wont_fix")
NOTE_STATES = ("active", "archived")
MAX_BRIEFING_ITEMS = 10
MAX_BRIEFING_CHARS = 1800
PREVIOUS_RUNS = 10
MAX_EARLIER_ISSUES = 30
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
    return [i for i in await store.list_records("knowledge", workspace_id=workspace_id)
            if in_scope(i, workspace_id, project_id, **scope)]


async def earlier_findings(store, workspace_id: str, project_id: str, journey_id: str | None = None,
                           before: float | None = None, limit: int = PREVIOUS_RUNS) -> list[tuple[dict, dict]]:
    """(run, finding with its review state) from earlier finished runs of the project."""
    runs = [r for r in await store.list_runs(200, workspace_id=workspace_id, project_id=project_id, status="done")
            if (not journey_id or r["request"]["journey"] == journey_id)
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


def issue_key(issue: dict) -> str:
    """The finding key a known issue is matched by; issues written by hand get one of their own."""
    return issue.get("finding_key") or f"issue:{issue['id']}"


async def earlier_issues(store, run: dict) -> list[dict]:
    """Problems already known before this run, offered to the model so it can say "this is the same one"."""
    req = run["request"]
    workspace_id, project_id = req.get("workspace_id") or "default", req.get("project_id")
    found: dict[str, dict] = {}
    if project_id:
        for i in await items(store, workspace_id, project_id, application_id=req.get("application_id")):
            if i["item_type"] == "known_issue":
                found.setdefault(issue_key(i), {"key": issue_key(i), "page": i.get("page") or "any page",
                                                "title": f"{i['title']}. {i['content']}"[:240]})
    for _, f in await earlier_findings(store, workspace_id, project_id, req["journey"], before=run["created_at"]):
        found.setdefault(f["key"], {"key": f["key"], "page": f["page"], "title": f["title"]})
    return [{"ref": f"E{n}", **issue} for n, issue in enumerate(list(found.values())[:MAX_EARLIER_ISSUES], 1)]


def _strip_auto(issue: dict, run_id: str) -> bool:
    """Drop what an earlier pass over this same run recorded on the issue (a re-analysis writes it again).
    Evidence a person attached is kept. True if anything was removed."""
    evidence = [e for e in issue.get("evidence", []) if not (e.get("auto") and e["run_id"] == run_id)]
    absent = [a for a in issue.get("absent_in", []) if a["run_id"] != run_id]
    changed = len(evidence) != len(issue.get("evidence", [])) or len(absent) != len(issue.get("absent_in", []))
    issue["evidence"], issue["absent_in"] = evidence, absent
    return changed


def _could_have_shown(issue: dict, req: dict, results: list[dict] | None, report: dict) -> bool:
    """May this run's silence count as evidence that the issue is gone? Only if the run did the same journey of the
    same application, some participant actually reached the page the issue is on, and no session was cut short or
    left unanalysed (a participant that never got there, or a missing analysis, shows nothing)."""
    if report.get("warnings") or report.get("partial") or results is None:
        return False
    if any(r.get("outcome") == "error" for r in results):
        return False
    if not issue.get("journey_id") or issue["journey_id"] != req["journey"]:
        return False
    if (issue.get("application_id") or None) != (req.get("application_id") or None):
        return False
    page = (issue.get("page") or "").strip("/").lower()
    return bool(page) and any(page_of(e["url"]).lower() == page for r in results for e in r.get("events", [])
                              if e.get("url"))


async def link_findings(store, run: dict, report: dict, results: list[dict] | None = None) -> dict:
    """After a project run: link findings to known issues and earlier rejections (HUMAN-07, 08, 09).
    `results` are the participants' recorded sessions, used to tell whether the run could have seen an issue."""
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
    for issue in issues:  # a second pass over this run replaces its first, it does not add to it
        if _strip_auto(issue, run["id"]):
            touched[issue["id"]] = issue
    for f in report["findings"]:
        if f["key"] in rejected:
            f["previously_rejected"] = rejected[f["key"]]
        match = next((i for i in issues if issue_key(i) == f["key"]), None)
        if not match:
            continue
        linked += 1
        f["known_issue"] = {"id": match["id"], "title": match["title"], "status": match["status"],
                            "basis": "the reviewing model judged it the same problem; check it"}
        if match["status"] in ("fixed", "verified"):
            f["known_issue"]["note"] = (f"Marked {match['status']} but observed again on version {version}: "
                                        "re-evaluate (possible regression).")
        issue = touched.setdefault(match["id"], match)
        issue.setdefault("evidence", []).append({"run_id": run["id"], "finding_id": f["id"], "version": version,
                                                 "at": now, "auto": True})
    keys_now = {f["key"] for f in report["findings"]}
    # an issue that did not appear is a candidate for verification, never an automatic one
    for issue in issues:
        if (issue.get("finding_key") and issue["finding_key"] not in keys_now
                and issue["status"] in ("fixed", "open", "in_progress") and _could_have_shown(issue, req, results, report)):
            issue = touched.setdefault(issue["id"], issue)
            issue.setdefault("absent_in", []).append({"run_id": run["id"], "version": version, "at": now})
    for issue in touched.values():
        issue["evidence"] = issue.get("evidence", [])[-30:]
        issue["absent_in"] = issue.get("absent_in", [])[-30:]
        await store.save_record("knowledge", {**issue, "updated_at": now})
    return {"linked": linked, "issues_updated": len(touched)}


def fix_note(who, project_id: str, journey_id: str, version: str, title: str, content: str, run_id: str | None) -> dict:
    """A fix note written when a run is repeated after changes: the next briefing hands it to the participants."""
    now = time.time()
    return {"id": f"kn_{secrets.token_hex(5)}", "workspace_id": who.workspace_id, "project_id": project_id,
            "item_type": "fix_note", "title": title[:160], "content": content[:4000], "status": "active",
            "severity": None, "owner": "", "application_id": None, "environment_id": None, "app_version": version,
            "journey_id": journey_id, "page": "", "run_id": run_id, "persona": None, "step": None,
            "source_type": "human", "author": who.actor, "created_at": now, "updated_at": now,
            "revisions": [], "evidence": [], "absent_in": []}
