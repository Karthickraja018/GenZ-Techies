"""REST endpoints. Handlers only touch the store; the worker does the running."""
import os
import re
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .. import config, findings
from ..runs import UnknownTwin, snapshot_twins
from ..store import ACTIVE

router = APIRouter()
RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
SHOT = re.compile(r"[A-Za-z0-9_]{1,60}\.jpg")
MAX_ACTIVE_RUNS = 3


class StartRun(BaseModel):
    journey: Literal["register", "buy"] = "buy"
    personas: list[str] = Field(default_factory=lambda: ["first_time", "low_vision", "impatient"],
                                min_length=1, max_length=8)
    twins: list[str] | None = Field(None, min_length=1, max_length=8)  # use instead of personas
    use_history: bool = True  # twins only: False gives a baseline without behavioural history
    decider: Literal["mock", "llm"] = "llm"
    version: Literal["v1", "v2"] = "v1"


class Review(BaseModel):
    status: Literal["accepted", "rejected", "pending"]
    comment: str = Field("", max_length=1000)
    reviewer: str = Field("ux-lead", max_length=60)


def require_token(x_run_token: str = Header("")):
    """Guards endpoints that spend quota or change data, when RUN_TOKEN is set."""
    expected = os.environ.get("RUN_TOKEN")
    if expected and not secrets.compare_digest(x_run_token.encode(), expected.encode()):
        raise HTTPException(401, "missing or wrong X-Run-Token header")


async def _run(request: Request, run_id: str) -> dict:
    run = await request.app.state.store.get_run(run_id) if RUN_ID.fullmatch(run_id) else None
    if not run:
        raise HTTPException(404, "run not found")
    return run


async def _report(request: Request, run_id: str) -> dict:
    await _run(request, run_id)
    store = request.app.state.store
    report = await store.get_report(run_id)
    if report is None:
        raise HTTPException(404, "no findings for this run yet")
    return findings.apply_reviews(report, await store.get_reviews(run_id))


def _view(run: dict) -> dict:
    return {**{k: v for k, v in run.items() if k not in ("claimed_by", "heartbeat_at")}, "run_id": run["id"]}


@router.get("/healthz")
def health():
    return {"ok": True}


@router.get("/api/status")
def status(request: Request):
    gateway = request.app.state.gateway
    return {
        "store": type(request.app.state.store).__name__,
        "llm_lanes": [{"name": l.name, "model": l.model} for l in gateway.available("decide")],
        "token_required": bool(os.environ.get("RUN_TOKEN")),
    }


@router.get("/api/personas")
def personas():
    return list(config.personas().values())


@router.get("/api/journeys")
def journeys():
    return list(config.journeys().values())


@router.post("/api/runs", status_code=202, dependencies=[Depends(require_token)])
async def start_run(body: StartRun, request: Request):
    if body.twins and "personas" in body.model_fields_set:
        raise HTTPException(400, "give either personas or twins, not both")
    if body.twins and not all(RUN_ID.fullmatch(t) for t in body.twins):
        raise HTTPException(400, "invalid twin id")
    unknown = [] if body.twins else [p for p in body.personas if p not in config.personas()]
    if unknown:
        raise HTTPException(400, f"unknown personas: {', '.join(unknown)}")
    if not (config.SHOP / body.version).exists():
        raise HTTPException(400, f"demo shop {body.version} does not exist")
    if body.decider == "llm" and not request.app.state.gateway.available("decide"):
        raise HTTPException(400, "no LLM API key configured (GEMINI_API_KEY or GROQ_API_KEY)")
    store = request.app.state.store
    if sum(r["status"] in ACTIVE for r in await store.list_runs()) >= MAX_ACTIVE_RUNS:
        raise HTTPException(429, "too many runs queued; wait for one to finish")
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{body.journey}-{body.version}-{secrets.token_hex(2)}"
    request_data = body.model_dump(exclude={"twins", "use_history"})
    request_data["personas"] = list(dict.fromkeys(body.personas))
    if body.twins:
        ids = list(dict.fromkeys(body.twins))
        try:
            snapshots = await snapshot_twins(store, ids, body.journey, body.use_history)
        except UnknownTwin as e:
            raise HTTPException(400, str(e))
        request_data.update(personas=ids, twins=ids, use_history=body.use_history, twin_snapshots=snapshots)
    await store.create_run({"id": run_id, "status": "queued", "request": request_data, "summary": [],
                            "finding_count": None, "error": None, "created_at": time.time(),
                            "claimed_by": None, "heartbeat_at": None, "finished_at": None})
    return {"run_id": run_id, "status": "queued"}


@router.get("/api/runs")
async def list_runs(request: Request):
    return [{**_view(r), "personas": [s["persona"] for s in r["summary"]],
             "completed": sum(s["outcome"] == "completed" for s in r["summary"]),
             "findings": r["finding_count"]} for r in await request.app.state.store.list_runs()]


@router.get("/api/runs/{run_id}")
async def get_run(run_id: str, request: Request):
    run = _view(await _run(request, run_id))
    if run["status"] in ("running", "analyzing") or not run["summary"]:  # live progress per persona
        run["summary"] = [{"persona": p["persona"], "journey": p["journey"], "outcome": p["outcome"],
                           "reason": p["reason"], "steps": len(p["events"]), "duration_s": p["duration_s"]}
                          for p in await request.app.state.store.get_persona_runs(run_id)]
    return run


@router.get("/api/runs/{run_id}/replay")
async def replay(run_id: str, request: Request, persona: str | None = None):
    """Step-by-step timeline per persona, with screenshot URLs. Works while the run is in progress."""
    await _run(request, run_id)
    out = []
    for p in await request.app.state.store.get_persona_runs(run_id):
        if persona and p["persona"] != persona:
            continue
        for ev in p["events"]:
            for key in ("screenshot", "screenshot_after"):
                if ev.get(key):
                    ev[f"{key}_url"] = f"/screenshots/{run_id}/{p['persona']}/{ev[key]}"
        out.append({k: p[k] for k in ("persona", "journey", "outcome", "reason", "steps", "duration_s", "events")})
    return out


@router.get("/screenshots/{run_id}/{persona_id}/{name}")
async def screenshot(run_id: str, persona_id: str, name: str, request: Request):
    if not (RUN_ID.fullmatch(run_id) and RUN_ID.fullmatch(persona_id) and SHOT.fullmatch(name)):
        raise HTTPException(404, "screenshot not found")
    data = await request.app.state.store.get_screenshot(run_id, persona_id, name)
    if data is None:
        raise HTTPException(404, "screenshot not found")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/api/runs/{run_id}/findings")
async def run_findings(run_id: str, request: Request, min_priority: float = 0, status: str | None = None):
    report = await _report(request, run_id)
    report["findings"] = [f for f in report["findings"]
                          if f["priority"] >= min_priority and (not status or f["review_status"] == status)]
    for f in report["findings"]:
        for e in f["evidence"]:
            if e.get("screenshot"):
                e["screenshot_url"] = f"/screenshots/{run_id}/{e['screenshot']}"
    return report


@router.get("/api/runs/{run_id}/report", response_class=PlainTextResponse)
async def run_report(run_id: str, request: Request):
    """Markdown report including the current review decisions."""
    report = await _report(request, run_id)
    summary = (await _run(request, run_id))["summary"]
    return PlainTextResponse(findings.render_md(run_id, report, summary), media_type="text/markdown; charset=utf-8")


@router.patch("/api/runs/{run_id}/findings/{finding_id}/review", dependencies=[Depends(require_token)])
async def review(run_id: str, finding_id: str, body: Review, request: Request):
    report = await _report(request, run_id)
    if finding_id not in {f["id"] for f in report["findings"]}:
        raise HTTPException(404, "finding not found")
    saved = {**body.model_dump(), "at": time.time()}
    await request.app.state.store.save_review(run_id, finding_id, saved)
    return saved


@router.get("/api/runs/{run_id}/metrics")
async def metrics(run_id: str, request: Request):
    f = (await _report(request, run_id))["findings"]
    summary = (await _run(request, run_id))["summary"]
    reviewed = [x for x in f if x["review_status"] != "pending"]
    accepted = [x for x in reviewed if x["review_status"] == "accepted"]
    return {
        "personas": len(summary),
        "journey_completion_rate": round(100 * sum(s["outcome"] == "completed" for s in summary) / max(len(summary), 1)),
        "total_findings": len(f),
        "by_band": {b: sum(x["priority_band"] == b for x in f) for b in ("critical", "high", "medium", "low")},
        "reviewed": len(reviewed),
        "finding_acceptance_rate": round(100 * len(accepted) / len(reviewed)) if reviewed else None,
        "evidence_backed_pct": round(100 * sum(bool(x["evidence"]) for x in f) / max(len(f), 1)),
    }
