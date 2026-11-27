"""Tester notes, known issues, handoffs, search, session summary and carry-forward work (M13)."""
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .. import knowledge
from .auth import Principal, audit, principal, writer, ws_of
from .projects import project
from .routes import _report, _run, run_workspace

router = APIRouter()
Status = Literal["open", "in_progress", "fixed", "verified", "wont_fix", "active", "archived"]
EDITABLE = ("title", "content", "status", "owner", "severity", "app_version", "page", "journey_id", "application_id")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ItemIn(Strict):
    item_type: Literal["tester_note", "known_issue", "fix_note", "handoff", "verification"]
    title: str = Field(min_length=1, max_length=160)
    content: str = Field("", max_length=4000)
    status: Status | None = None
    severity: Literal["critical", "high", "medium", "low"] | None = None
    owner: str = Field("", max_length=60)
    application_id: str | None = Field(None, max_length=80)
    environment_id: str | None = Field(None, max_length=40)
    app_version: str = Field("", max_length=40)
    journey_id: str | None = Field(None, max_length=80)
    page: str = Field("", max_length=200)
    run_id: str | None = Field(None, max_length=80)
    persona: str | None = Field(None, max_length=80)
    step: int | None = Field(None, ge=0)
    finding_id: str | None = Field(None, max_length=20)


class ItemPatch(Strict):
    title: str | None = Field(None, min_length=1, max_length=160)
    content: str | None = Field(None, max_length=4000)
    status: Status | None = None
    severity: Literal["critical", "high", "medium", "low"] | None = None
    owner: str | None = Field(None, max_length=60)
    app_version: str | None = Field(None, max_length=40)
    reason: str = Field(min_length=1, max_length=500)
    verification_run_id: str | None = Field(None, max_length=80)
    reviewer_confirmed: bool = False


class NoteIn(Strict):
    title: str = Field("Note on finding", min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=4000)


def _default_status(item_type: str) -> str:
    return "open" if item_type == "known_issue" else "active"


async def _item(request: Request, item_id: str, who: Principal) -> dict:
    found = await request.app.state.store.get_record("knowledge", item_id) if len(item_id) < 40 else None
    if not found or found["workspace_id"] != who.workspace_id:
        raise HTTPException(404, "knowledge item not found")
    return found


async def _create(request: Request, who: Principal, project_id: str | None, body: ItemIn) -> dict:
    store = request.app.state.store
    data = body.model_dump()
    allowed = knowledge.ISSUE_STATES if body.item_type == "known_issue" else knowledge.NOTE_STATES
    status = data.pop("status") or _default_status(body.item_type)
    if status not in allowed:
        raise HTTPException(400, f"a {body.item_type.replace('_', ' ')} can be {', '.join(allowed)}")
    if body.item_type == "known_issue" and status == "verified":
        raise HTTPException(400, "a new issue cannot start as verified")
    if body.run_id:
        run = await _run(request, body.run_id, who)
        if run["request"].get("project_id") != project_id:
            raise HTTPException(400, "that run belongs to another project")
        data["app_version"] = data["app_version"] or run["request"]["version"]
        data["journey_id"] = data["journey_id"] or run["request"]["journey"]
        if body.finding_id:
            report = await _report(request, body.run_id, who)
            finding = next((f for f in report["findings"] if f["id"] == body.finding_id), None)
            if not finding:
                raise HTTPException(404, "finding not found")
            data["page"] = data["page"] or finding["page"]
            if body.item_type == "known_issue":
                data["finding_key"] = finding["key"]
                data["severity"] = data["severity"] or finding["severity"]
    now = time.time()
    item = {"id": f"kn_{secrets.token_hex(5)}", "workspace_id": who.workspace_id, "project_id": project_id, **data,
            "status": status, "source_type": "human", "author": who.actor, "created_at": now, "updated_at": now,
            "revisions": [], "evidence": [], "absent_in": []}
    if body.item_type == "known_issue" and body.run_id and body.finding_id:
        item["evidence"].append({"run_id": body.run_id, "finding_id": body.finding_id, "version": data["app_version"],
                                 "at": now, "confidence": 1.0})
    await store.save_record("knowledge", item)
    await audit(store, who, f"knowledge.{body.item_type}.created", f"knowledge:{item['id']}", body.title)
    return item


@router.get("/api/projects/{project_id}/knowledge")
async def list_knowledge(project_id: str, request: Request, q: str = "", item_type: str | None = None,
                         status: str | None = None, version: str | None = None, owner: str | None = None,
                         who: Principal = Depends(principal)):
    await project(request, project_id, who)
    rows = await knowledge.items(request.app.state.store, who.workspace_id, project_id)
    words = q.lower().split()
    rows = [i for i in rows if (not item_type or i["item_type"] == item_type) and (not status or i["status"] == status)
            and (not version or i.get("app_version") == version) and (not owner or i.get("owner") == owner)
            and all(w in f"{i['title']} {i['content']} {i.get('page', '')}".lower() for w in words)]
    return sorted(rows, key=lambda i: -i["updated_at"])


@router.post("/api/projects/{project_id}/knowledge", status_code=201)
async def create_knowledge(project_id: str, body: ItemIn, request: Request, who: Principal = Depends(writer)):
    await project(request, project_id, who)
    return await _create(request, who, project_id, body)


@router.get("/api/projects/{project_id}/known-issues")
async def known_issues(project_id: str, request: Request, status: str | None = None,
                       who: Principal = Depends(principal)):
    return await list_knowledge(project_id, request, "", "known_issue", status, None, None, who)


@router.get("/api/knowledge/{item_id}")
async def get_knowledge(item_id: str, request: Request, who: Principal = Depends(principal)):
    return await _item(request, item_id, who)


@router.patch("/api/knowledge/{item_id}")
async def edit_knowledge(item_id: str, body: ItemPatch, request: Request, who: Principal = Depends(writer)):
    """Every change keeps the old value, who changed it and why (HUMAN-03, HUMAN-14)."""
    store = request.app.state.store
    item = await _item(request, item_id, who)
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if k in EDITABLE and v != item.get(k)}
    if not changes:
        raise HTTPException(400, "nothing changed")
    if "status" in changes:
        allowed = knowledge.ISSUE_STATES if item["item_type"] == "known_issue" else knowledge.NOTE_STATES
        if changes["status"] not in allowed:
            raise HTTPException(400, f"status must be one of {', '.join(allowed)}")
        if changes["status"] == "verified":  # a note saying "fixed" is not proof (HUMAN-09, FIND-13)
            run_ok = False
            if body.verification_run_id:
                run = await _run(request, body.verification_run_id, who)
                run_ok = (run["status"] == "done" and run["request"].get("project_id") == item["project_id"]
                          and any(a["run_id"] == run["id"] for a in item.get("absent_in", [])))
                if not run_ok:
                    raise HTTPException(400, "that run did not show the issue as absent; choose a run listed under "
                                             "'not observed in', or confirm it yourself")
            if not (run_ok or body.reviewer_confirmed):
                raise HTTPException(400, "verification needs a later run where the issue was not observed, "
                                         "or your explicit confirmation")
            changes["verification"] = {"run_id": body.verification_run_id, "reviewer_confirmed": body.reviewer_confirmed,
                                       "by": who.actor, "at": time.time()}
    now = time.time()
    revision = {"at": now, "by": who.actor, "reason": body.reason,
                "changes": {k: [item.get(k), v] for k, v in changes.items() if k != "verification"}}
    item = {**item, **changes, "updated_at": now, "revisions": [*item.get("revisions", []), revision]}
    await store.save_record("knowledge", item)
    await audit(store, who, "knowledge.updated", f"knowledge:{item_id}",
                f"{', '.join(revision['changes'])}: {body.reason}")
    return item


@router.post("/api/runs/{run_id}/findings/{finding_id}/notes", status_code=201)
async def note_on_finding(run_id: str, finding_id: str, body: NoteIn, request: Request,
                          who: Principal = Depends(writer)):
    run = await _run(request, run_id, who)
    item = ItemIn(item_type="tester_note", title=body.title, content=body.content, run_id=run_id,
                  finding_id=finding_id)
    return await _create(request, who, run["request"].get("project_id"), item)


@router.get("/api/runs/{run_id}/findings/{finding_id}/notes")
async def finding_notes(run_id: str, finding_id: str, request: Request, who: Principal = Depends(principal)):
    run = await _run(request, run_id, who)
    rows = await knowledge.items(request.app.state.store, who.workspace_id, run["request"].get("project_id"))
    return sorted([i for i in rows if i.get("run_id") == run_id and i.get("finding_id") == finding_id],
                  key=lambda i: i["created_at"])


@router.get("/api/projects/{project_id}/search")
async def search(project_id: str, request: Request, q: str = "", who: Principal = Depends(principal)):
    """Notes, known issues, findings and review comments (HUMAN-11). Every hit links to its source."""
    await project(request, project_id, who)
    store = request.app.state.store
    words = q.lower().split()
    if not words:
        return []
    hits = []
    for i in await knowledge.items(store, who.workspace_id, project_id):
        if all(w in f"{i['title']} {i['content']}".lower() for w in words):
            hits.append({"type": i["item_type"], "id": i["id"], "title": i["title"], "status": i["status"],
                         "source_type": i["source_type"], "at": i["updated_at"], "link": f"/knowledge/{i['id']}"})
    for run, f in await knowledge.earlier_findings(store, who.workspace_id, project_id, limit=25):
        text = f"{f['title']} {f['detail']} {f.get('review_comment', '')}".lower()
        if all(w in text for w in words):
            hits.append({"type": "finding", "id": f"{run['id']}/{f['id']}", "title": f["title"],
                         "status": f["review_status"], "source_type": "deterministic_check" if f["source"] != "llm"
                         else "llm_inference", "version": run["request"]["version"], "at": run["created_at"],
                         "comment": f.get("review_comment"), "link": f"/runs/{run['id']}/findings?finding={f['id']}"})
    return sorted(hits, key=lambda h: -h["at"])[:100]


@router.get("/api/projects/{project_id}/summary")
async def session_summary(project_id: str, request: Request, days: int = 7, who: Principal = Depends(principal)):
    """What was tested, found, reviewed, fixed and what remains (HUMAN-04, HUMAN-05). Counts only, no guesses."""
    await project(request, project_id, who)
    store = request.app.state.store
    since = time.time() - max(1, min(days, 90)) * 86400
    runs = [r for r in await store.list_runs(1000) if run_workspace(r) == who.workspace_id
            and r["request"].get("project_id") == project_id and r["created_at"] >= since]
    found = await knowledge.earlier_findings(store, who.workspace_id, project_id, limit=25)
    recent = [(r, f) for r, f in found if r["created_at"] >= since]
    items = await knowledge.items(store, who.workspace_id, project_id)
    issues = [i for i in items if i["item_type"] == "known_issue"]
    changed = [(i, rev) for i in issues for rev in i.get("revisions", []) if rev["at"] >= since and "status" in rev["changes"]]
    open_work = sorted(
        [{"type": "known_issue", "id": i["id"], "title": i["title"], "status": i["status"], "severity": i.get("severity"),
          "owner": i.get("owner", ""), "link": f"/knowledge/{i['id']}"} for i in issues
         if i["status"] in ("open", "in_progress", "fixed")]
        + [{"type": "finding", "id": f"{r['id']}/{f['id']}", "title": f["title"], "status": "pending review",
            "severity": f["severity"], "owner": "", "link": f"/runs/{r['id']}/findings?finding={f['id']}"}
           for r, f in found[:200] if f["review_status"] == "pending" and f["priority_band"] in ("critical", "high")]
        + [{"type": "handoff", "id": i["id"], "title": i["title"], "status": i["status"], "severity": None,
            "owner": i.get("owner", ""), "link": f"/knowledge/{i['id']}"} for i in items
           if i["item_type"] == "handoff" and i["status"] == "active"],
        key=lambda w: (knowledge.SEVERITY_RANK.get(w["severity"], 4), w["title"]))
    review_counts = {s: sum(f["review_status"] == s for _, f in recent) for s in ("accepted", "rejected", "pending")}
    return {
        "since": since, "days": days,
        "runs": [{"run_id": r["id"], "status": r["status"], "journey": r["request"]["journey"],
                  "version": r["request"]["version"], "created_at": r["created_at"]} for r in runs],
        "findings": {"total": len(recent), **review_counts},
        "status_changes": [{"id": i["id"], "title": i["title"], "from": rev["changes"]["status"][0],
                            "to": rev["changes"]["status"][1], "by": rev["by"]["name"], "reason": rev["reason"],
                            "at": rev["at"]} for i, rev in sorted(changed, key=lambda x: -x[1]["at"])],
        "notes_added": [{"id": i["id"], "type": i["item_type"], "title": i["title"], "by": i["author"]["name"],
                         "at": i["created_at"]} for i in items if i["created_at"] >= since and i["item_type"] != "known_issue"],
        "open_work": open_work,
        "text": (f"In the last {days} days: {len(runs)} runs, {len(recent)} findings ({review_counts['accepted']} accepted, "
                 f"{review_counts['rejected']} rejected, {review_counts['pending']} pending), "
                 f"{sum(1 for _, rev in changed if rev['changes']['status'][1] in ('fixed', 'verified'))} issues marked "
                 f"fixed or verified, {len(open_work)} items still open."),
    }


@router.get("/api/runs/{run_id}/briefing")
async def run_briefing(run_id: str, request: Request, who: Principal = Depends(principal)):
    """The knowledge given to the agent before this run (stored with the run)."""
    run = await _run(request, run_id, who)
    return run["request"].get("briefing") or {"status": "not recorded", "items": [], "text": ""}
