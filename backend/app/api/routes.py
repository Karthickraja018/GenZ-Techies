"""Run, replay, findings, evidence and report endpoints. Handlers only touch the store; the worker runs.

All data endpoints require a signed-in principal and only see their workspace's runs.
"""
import asyncio
import base64
import logging
import os
import re
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .. import aggregate, config, findings, knowledge, llm_keys, maintenance, pipeline, run_summary, security, worker
from ..agent.agent import feedback_ms
from ..findings import reviews as review_log
from ..llm import ledger as ledgers
from ..llm.images import shrink
from ..runs import UnknownTwin, snapshot_twins
from ..store import ACTIVE
from .auth import Principal, audit, owner, principal, signup_open, writer, ws_of
from .targets import application, resolve_journey

log = logging.getLogger("api")
router = APIRouter()
RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
SHOT = re.compile(r"[A-Za-z0-9_]{1,60}\.jpg")
VERSION = re.compile(r"[A-Za-z0-9._-]{1,40}")
MAX_ACTIVE_RUNS = 3  # queued or running runs per workspace; MAX_ACTIVE_RUNS_TOTAL (default 10) bounds the server
PDF_EXPORTS = asyncio.Semaphore(1)  # each export starts a Chromium: one at a time keeps a small server alive


def _limit(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


class StartRun(BaseModel):
    journey: str = Field("buy", pattern=r"^[A-Za-z0-9_-]{1,80}$")
    personas: list[str] = Field(default_factory=lambda: ["first_time", "low_vision", "impatient"],
                                min_length=1, max_length=8)
    twins: list[str] | None = Field(None, min_length=1, max_length=8)  # use instead of personas
    use_history: bool = True  # twins only: False gives a baseline without behavioural history
    version: str = Field("v1", max_length=40)  # demo shop version, or the tested build of an application
    project_id: str | None = Field(None, max_length=80)
    application_id: str | None = Field(None, max_length=80)
    environment_id: str | None = Field(None, max_length=40)


class Review(BaseModel):
    status: Literal["accepted", "rejected", "pending"]
    comment: str = Field("", max_length=1000)
    reviewer: str = Field("", max_length=60, description="Ignored: the signed-in person's name is recorded.")


def run_workspace(run: dict) -> str:
    return run["request"].get("workspace_id") or "default"


async def _run(request: Request, run_id: str, who: Principal) -> dict:
    run = await request.app.state.store.get_run(run_id) if RUN_ID.fullmatch(run_id) else None
    if not run or run_workspace(run) != who.workspace_id:
        raise HTTPException(404, "run not found")
    return run


async def _report(request: Request, run_id: str, who: Principal) -> dict:
    await _run(request, run_id, who)
    store = request.app.state.store
    report, reviews = await asyncio.gather(store.get_report(run_id), store.get_reviews(run_id))
    if report is None:
        raise HTTPException(404, "no findings for this run yet")
    return findings.apply_reviews(report, reviews)


def shot_url(run_id: str, ref: str) -> str:
    """A signed link: <img> tags cannot send the Authorization header."""
    return security.sign(f"/screenshots/{run_id}/{ref}")


def _view(run: dict) -> dict:
    return {**{k: v for k, v in run.items() if k != "claimed_by"}, "run_id": run["id"]}


@router.get("/healthz")
def health():
    return {"ok": True}


_schema_seen: dict = {"at": 0.0, "problems": []}


async def _schema_problems(store) -> list[str]:
    """Checked at most once a minute: the answer only changes when someone runs a migration."""
    if time.time() - _schema_seen["at"] > 60:
        _schema_seen.update(at=time.time(), problems=await store.schema_problems())
    return _schema_seen["problems"]


@router.get("/api/status")
async def status(request: Request):
    """Public health summary: no keys, URLs or connection strings."""
    gateway, store = request.app.state.gateway, request.app.state.store
    try:
        await store.list_runs(1)
        store_state = {"ok": True}
        problems = await _schema_problems(store)
        if problems:
            store_state = {"ok": False, "error": "database schema is incomplete", "missing": problems}
    except Exception as e:
        store_state = {"ok": False, "error": type(e).__name__}
    last = worker.LAST_POLL
    return {
        "store": type(store).__name__, "store_health": store_state,
        "llm_lanes": [{"name": l.name, "model": l.model, "rpm": l.rpm, "vision": l.vision}
                      for l in gateway.available("decide")],
        "token_required": bool(os.environ.get("RUN_TOKEN")),
        "auth": {"signup": await signup_open(store)},
        "worker_enabled": os.environ.get("WORKER_ENABLED", "1") == "1",
        "worker_last_poll_s": round(time.time() - last, 1) if last else None,
        "shop_versions": [v for v in ("v1", "v2") if (config.SHOP / v).exists()],
        "max_active_runs": MAX_ACTIVE_RUNS,
        "max_runs_per_day": _limit("MAX_RUNS_PER_DAY", 40),
        "token_budget": ledgers.budget_from_env(),
        "limits": {"max_steps": 60, "step_timeout_ms": int(os.environ.get("STEP_TIMEOUT_MS", "8000")),
                   "persona_timeout_s": int(os.environ.get("PERSONA_TIMEOUT_S", "600")),
                   "run_timeout_s": int(os.environ.get("RUN_TIMEOUT_S", "1800")),
                   "concurrent_participants": int(os.environ.get("MAX_CONCURRENT_PERSONAS", "1")),
                   "feedback_window_ms": feedback_ms()},
        "browser": {"viewport_width": [320, 1920], "viewport_height": [480, 1200], "zoom": [1.0, 3.0],
                    "keyboard_only": True, "unsupported": ["screen reader", "touch", "slow network"]},
        "external_targets": {"private_addresses_allowed": security.private_targets_allowed()},
        "secret_key_configured": security.has_stable_key(),
    }


@router.get("/api/personas")
def personas(who: Principal = Depends(principal)):
    return list(config.personas().values())


async def _target(request: Request, who: Principal, body: StartRun, journey: dict) -> dict | None:
    """Resolve the application environment and check it is reachable before spending any LLM quota."""
    if not body.application_id:
        if journey["application_id"] != "demo-shop":
            raise HTTPException(400, "this journey belongs to an application; choose its environment")
        if not (config.SHOP / body.version).exists():
            raise HTTPException(400, f"demo shop {body.version} does not exist")
        return None
    app = await application(request, who, body.application_id)
    if app["archived"]:
        raise HTTPException(400, "this application is archived")
    if journey["application_id"] != app["id"]:
        raise HTTPException(400, "this journey does not belong to the chosen application")
    env = next((e for e in app["environments"] if e["id"] == body.environment_id), None)
    if not env:
        raise HTTPException(400, "choose one of the application's environments")
    if not VERSION.fullmatch(body.version):
        raise HTTPException(400, "the application version may use letters, digits, '.', '_' and '-' only")
    check = await security.preflight(f"{env['base_url']}/{journey['start_path']}")
    if not check["ok"]:
        raise HTTPException(400, f"preflight failed for {check['url']}: {check['reason']}. Nothing was run.")
    return {"application_id": app["id"], "application_name": app["name"], "environment_id": env["id"],
            "environment_name": env["name"], "base_url": env["base_url"],
            "allowed_hosts": env.get("allowed_hosts", []), "preflight": check}


async def _check_run_limits(store, workspace_id: str):
    """One workspace cannot fill the queue or the day for everyone: runs in progress per workspace and in total, and
    runs started in the last 24 hours per workspace. (Counted when the run is created, so two requests at the very
    same moment can pass together: the limits are guard rails, not exact quotas.)"""
    async def active(workspace: str | None) -> int:
        return sum(len(rows) for rows in await asyncio.gather(
            *(store.list_runs(100, workspace_id=workspace, status=s) for s in ACTIVE)))

    if await active(workspace_id) >= MAX_ACTIVE_RUNS:
        raise HTTPException(429, f"this workspace already has {MAX_ACTIVE_RUNS} runs waiting or running; "
                                 "wait for one to finish")
    if await active(None) >= _limit("MAX_ACTIVE_RUNS_TOTAL", 10):
        raise HTTPException(429, "the server is busy; try again in a few minutes")
    per_day = _limit("MAX_RUNS_PER_DAY", 40)
    if per_day:
        recent = [r for r in await store.list_runs(per_day, workspace_id=workspace_id)
                  if r["created_at"] > time.time() - 86400]
        if len(recent) >= per_day:
            raise HTTPException(429, f"this workspace has started {per_day} runs in the last 24 hours, the daily limit")


@router.post("/api/runs", status_code=202)
async def start_run(body: StartRun, request: Request, who: Principal = Depends(writer)):
    return await _start(body, request, who)


async def _start(body: StartRun, request: Request, who: Principal, rerun_of: str | None = None,
                 change_note: str = "") -> dict:
    store = request.app.state.store
    if body.twins and "personas" in body.model_fields_set:
        raise HTTPException(400, "give either personas or twins, not both")
    ids = body.twins or body.personas
    if len(set(ids)) != len(ids):
        raise HTTPException(400, "each participant can be chosen only once")
    if body.twins and not all(RUN_ID.fullmatch(t) for t in body.twins):
        raise HTTPException(400, "invalid twin id")
    unknown = [] if body.twins else [p for p in body.personas if p not in config.personas()]
    if unknown:
        raise HTTPException(400, f"unknown personas: {', '.join(unknown)}")
    journey = await resolve_journey(request, who, body.journey)
    if not journey["active"]:
        raise HTTPException(400, "this journey is inactive; activate it first")
    if body.project_id:
        project = await store.get_record("project", body.project_id) if RUN_ID.fullmatch(body.project_id) else None
        if not project or ws_of(project) != who.workspace_id:
            raise HTTPException(400, "unknown project")
        if project["archived"]:
            raise HTTPException(400, "this project is archived; restore it before starting a run")
    gateway = await llm_keys.gateway_for(store, request.app.state.gateway, who.workspace_id)
    if not all(gateway.available(role) for role in ("decide", findings.engine.ROLE)):
        raise HTTPException(400, "no LLM API key configured: add one under AI providers, "
                                 "or set a provider key such as GEMINI_API_KEY on the server")
    await _check_run_limits(store, who.workspace_id)
    target = await _target(request, who, body, journey)
    safe_version = re.sub(r"[^A-Za-z0-9_-]", "_", body.version)
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{body.journey}-{safe_version}-{secrets.token_hex(2)}"[-80:]
    request_data = body.model_dump(exclude={"twins", "use_history", "application_id", "environment_id"})
    request_data.update(workspace_id=who.workspace_id, started_by=who.actor, journey_snapshot=journey,
                        application_id=body.application_id)
    if target:
        request_data["target"] = target
    if body.twins:
        try:
            snapshots = await snapshot_twins(store, body.twins, body.journey, body.use_history, who.workspace_id)
        except UnknownTwin as e:
            raise HTTPException(400, str(e))
        request_data.update(personas=body.twins, twins=body.twins, use_history=body.use_history,
                            twin_snapshots=snapshots)
    if rerun_of:
        request_data["rerun_of"] = rerun_of
    if change_note and body.project_id:  # participants read what changed, as a fix note in the project's knowledge
        await store.save_record("knowledge", knowledge.fix_note(
            who, body.project_id, body.journey, body.version, f"Changes before the rerun of {rerun_of}", change_note,
            rerun_of))
    request_data["briefing"] = await knowledge.briefing(store, who.workspace_id, body.project_id,
                                                        body.application_id, body.journey)
    await store.create_run({"id": run_id, "status": "queued", "request": request_data, "summary": [],
                            "finding_count": None, "error": None, "created_at": time.time(),
                            "claimed_by": None, "heartbeat_at": None, "finished_at": None})
    await audit(store, who, "run.queued", f"run:{run_id}", f"{body.journey} {body.version}")
    return {"run_id": run_id, "status": "queued"}


class Rerun(BaseModel):
    version: str | None = Field(None, max_length=40, description="Test another build, e.g. the fixed one.")
    change_note: str = Field("", max_length=4000, description="What was changed; participants receive it as context.")


@router.post("/api/runs/{run_id}/rerun", status_code=202)
async def rerun(run_id: str, body: Rerun, request: Request, who: Principal = Depends(writer)):
    """Start the same test again after fixes. The journey, participants, application and environment come from the
    original run; the address of the environment, the journey definition and the twins are read afresh, so a fix
    deployed to a new address, an edited journey and updated twins are all picked up."""
    store = request.app.state.store
    old = await _run(request, run_id, who)
    if old["status"] in ACTIVE:
        raise HTTPException(409, "this run is still in progress; wait for it to finish or cancel it")
    req = old["request"]
    target = req.get("target") or {}
    twins = req.get("twins")
    try:
        start = StartRun(
            journey=req["journey"], version=body.version or req["version"], project_id=req.get("project_id"),
            application_id=req.get("application_id") or target.get("application_id"),
            environment_id=target.get("environment_id"),
            **({"twins": twins, "use_history": req.get("use_history", True)} if twins
               else {"personas": req["personas"]}))
    except ValueError as e:
        raise HTTPException(400, f"this run cannot be repeated: {e}")
    try:
        started = await _start(start, request, who, rerun_of=run_id, change_note=body.change_note.strip())
    except HTTPException as e:
        if e.status_code == 404 and "journey" in str(e.detail):
            raise HTTPException(400, "the journey of this run no longer exists")
        raise
    await audit(store, who, "run.rerun", f"run:{started['run_id']}", f"repeat of {run_id}")
    return {**started, "rerun_of": run_id}


@router.get("/api/runs/{run_id}/summary")
async def run_summary_view(run_id: str, request: Request, who: Principal = Depends(principal)):
    """Headline, completion, findings by priority, top issues and the change since the previous run."""
    run = await _run(request, run_id, who)
    return await run_summary.build(request.app.state.store, run)


@router.get("/api/runs/{run_id}/fix-verification")
async def fix_verification(run_id: str, request: Request, who: Principal = Depends(principal)):
    """For a rerun: which findings of the original run are fixed, still present, or new."""
    run = await _run(request, run_id, who)
    original = run["request"].get("rerun_of")
    if not original:
        raise HTTPException(404, "this run is not a rerun")
    store = request.app.state.store
    before, after = await asyncio.gather(store.get_run(original), store.get_report(run_id))
    if not before or run_workspace(before) != who.workspace_id:
        raise HTTPException(404, "the original run no longer exists")
    old_report, reviews = await asyncio.gather(store.get_report(original), store.get_reviews(original))
    result = run_summary.verify_fixes(findings.apply_reviews(old_report, reviews) if old_report else None, after)
    if result is None:
        raise HTTPException(404, "findings of one of the two runs are not available yet")
    return {"run_id": run_id, "original_run_id": original, **result}


@router.get("/api/runs")
async def list_runs(request: Request, project_id: str | None = None, who: Principal = Depends(principal)):
    mine = await request.app.state.store.list_runs(1000 if project_id else 50, workspace_id=who.workspace_id,
                                                   project_id=project_id)
    return [{**_view(r), "personas": [s["persona"] for s in r["summary"]],
             "completed": sum(s["outcome"] == "completed" for s in r["summary"]),
             "findings": r["finding_count"]} for r in mine]


@router.get("/api/runs/{run_id}")
async def get_run(run_id: str, request: Request, who: Principal = Depends(principal)):
    run = _view(await _run(request, run_id, who))
    if run["status"] in ("running", "analyzing") or not run["summary"]:  # live progress per persona
        run["summary"] = [{"persona": p["persona"], "journey": p["journey"], "outcome": p["outcome"],
                           "reason": p["reason"], "steps": len(p["events"]), "duration_s": p["duration_s"]}
                          for p in await request.app.state.store.get_persona_runs(run_id)]
    return run


@router.delete("/api/runs/{run_id}", status_code=204)
async def delete_run(run_id: str, request: Request, who: Principal = Depends(owner)):
    """Remove a finished run for good: its evidence, screenshots, findings, reviews and clusters. Knowledge items
    that cite it stay (they are the team's notes); they keep the run id as plain text."""
    run = await _run(request, run_id, who)
    if run["status"] in ACTIVE:
        raise HTTPException(409, "cancel the run before deleting it")
    await maintenance.delete_run(request.app.state.store, run_id)
    await audit(request.app.state.store, who, "run.deleted", f"run:{run_id}", f"{run['request']['journey']} "
                f"{run['request']['version']}")


@router.post("/api/runs/{run_id}/cancel")
async def cancel_run(run_id: str, request: Request, who: Principal = Depends(writer)):
    store = request.app.state.store
    run = await _run(request, run_id, who)
    if run["status"] == "queued":
        await store.update_run(run_id, status="cancelled", finished_at=time.time(), cancel_requested=True)
    elif run["status"] in ("running", "analyzing"):
        await store.update_run(run_id, cancel_requested=True)
    else:
        raise HTTPException(409, f"the run is already {run['status']}")
    await audit(store, who, "run.cancel_requested", f"run:{run_id}")
    return {"run_id": run_id, "cancel_requested": True}


@router.get("/api/runs/{run_id}/replay")
async def replay(run_id: str, request: Request, persona: str | None = None, who: Principal = Depends(principal)):
    """Step-by-step timeline per persona, with screenshot URLs. Works while the run is in progress."""
    await _run(request, run_id, who)
    out = []
    for p in await request.app.state.store.get_persona_runs(run_id):
        if persona and p["persona"] != persona:
            continue
        network = p.get("network", [])
        for ev in p["events"]:
            for key in ("screenshot", "screenshot_after"):
                if ev.get(key):
                    ev[f"{key}_url"] = shot_url(run_id, f"{p['persona']}/{ev[key]}")
            ev["network_count"] = sum(n["step"] == ev["step"] and n["type"] == "request" for n in network)
        out.append({**{k: p[k] for k in ("persona", "journey", "outcome", "reason", "steps", "duration_s", "events")},
                    "console": p.get("console", []), "capture": p.get("capture"),
                    "ground_truth": p.get("ground_truth"), "blocked_requests": p.get("blocked_requests", [])})
    return out


@router.get("/screenshots/{run_id}/{persona_id}/{name}")
async def screenshot(run_id: str, persona_id: str, name: str, request: Request, exp: str | None = None,
                     sig: str | None = None):
    if not (RUN_ID.fullmatch(run_id) and RUN_ID.fullmatch(persona_id) and SHOT.fullmatch(name)):
        raise HTTPException(404, "screenshot not found")
    if not security.verify(f"/screenshots/{run_id}/{persona_id}/{name}", exp, sig):
        who = await principal(request, request.headers.get("authorization", ""),
                              request.headers.get("x-run-token", ""), request.headers.get("x-workspace", ""))
        await _run(request, run_id, who)
    data = await request.app.state.store.get_screenshot(run_id, persona_id, name)
    if data is None:
        raise HTTPException(404, "screenshot not found")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


def _with_links(run_id: str, report: dict) -> dict:
    for f in report["findings"]:
        for e in f["evidence"]:
            if e.get("screenshot"):
                e["screenshot_url"] = shot_url(run_id, e["screenshot"])
    return report


@router.get("/api/runs/{run_id}/findings")
async def run_findings(run_id: str, request: Request, min_priority: float = 0, status: str | None = None,
                       who: Principal = Depends(principal)):
    report = _with_links(run_id, await _report(request, run_id, who))
    tickets = {t["finding_id"]: t for t in await request.app.state.store.list_records(
        "jira_ticket", contains={"run_id": run_id})}
    for f in report["findings"]:
        if f["id"] in tickets:  # exported already: shown, and skipped when exporting again
            f["jira"] = {"key": tickets[f["id"]]["key"], "url": tickets[f["id"]]["url"]}
    report["findings"] = [f for f in report["findings"]
                          if f["priority"] >= min_priority and (not status or f["review_status"] == status)]
    return report


@router.get("/api/findings")
async def all_findings(request: Request, project_id: str | None = None, status: str | None = None,
                       band: str | None = None, who: Principal = Depends(principal)):
    """Findings across the 25 newest finished runs of the workspace (or one project)."""
    store = request.app.state.store
    runs = await store.list_runs(25, workspace_id=who.workspace_id, project_id=project_id, status="done")

    async def one(run):
        report = await store.get_report(run["id"])
        if not report:
            return []
        report = findings.apply_reviews(report, await store.get_reviews(run["id"]))
        return [{**{k: f[k] for k in ("id", "key", "title", "page", "category", "severity", "priority",
                                      "priority_band", "review_status", "personas")},
                 "known_issue": f.get("known_issue"),
                 "run_id": run["id"], "version": run["request"]["version"], "journey": run["request"]["journey"],
                 "created_at": run["created_at"]} for f in report["findings"]]

    rows = [f for group in await asyncio.gather(*(one(r) for r in runs)) for f in group]
    return [f for f in rows if (not status or f["review_status"] == status) and (not band or f["priority_band"] == band)]


@router.get("/api/runs/{run_id}/findings.csv", response_class=PlainTextResponse)
async def run_findings_csv(run_id: str, request: Request, who: Principal = Depends(principal)):
    report = await _report(request, run_id, who)
    run = await _run(request, run_id, who)
    await audit(request.app.state.store, who, "export.csv", f"run:{run_id}", f"{len(report['findings'])} findings")
    return PlainTextResponse(findings.render_csv(run_id, report, run), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="findings-{run_id}.csv"'})


def app_url(request: Request) -> str:
    """The frontend's address for links in exports: the caller's Origin (if it is a plain origin), else APP_URL."""
    origin = request.headers.get("origin") or os.environ.get("APP_URL", "")
    return origin.rstrip("/") if re.fullmatch(r"https?://[A-Za-z0-9.:\[\]-]{1,200}/?", origin) else ""


async def _markdown(request: Request, run_id: str, who: Principal, image_markers: bool = False) -> str:
    store = request.app.state.store
    report = await _report(request, run_id, who)
    run = await _run(request, run_id, who)
    record = await store.get_record("aggregation", run_id)
    clusters = None
    if record:
        reviews = await asyncio.gather(*(store.get_record("cluster_review", c["id"]) for c in record["clusters"]))
        clusters = [aggregate.with_reviews(c, r) for c, r in zip(record["clusters"], reviews)]
    return findings.render_md(run_id, report, run["summary"], run, clusters, app_url(request), image_markers)


@router.get("/api/runs/{run_id}/report", response_class=PlainTextResponse)
async def run_report(run_id: str, request: Request, who: Principal = Depends(principal)):
    """Markdown report including the current review decisions."""
    return PlainTextResponse(await _markdown(request, run_id, who), media_type="text/markdown; charset=utf-8")


async def _report_images(request: Request, run_id: str, who: Principal, limit: int = 25) -> dict[str, str]:
    """A small copy of each finding's first screenshot, as a data: URL, for the PDF."""
    store = request.app.state.store
    refs = [r for f in (await _report(request, run_id, who))["findings"][:limit] if (r := findings.evidence_ref(f))]

    async def one(ref: str):
        persona, _, name = ref.partition("/")
        try:
            data = await store.get_screenshot(run_id, persona, name)
        except Exception:
            return None
        return (ref, "data:image/jpeg;base64," + base64.b64encode(shrink(data, 720, 60)).decode()) if data else None

    return dict(x for x in await asyncio.gather(*(one(r) for r in dict.fromkeys(refs))) if x)


@router.get("/api/runs/{run_id}/report.pdf")
async def run_report_pdf(run_id: str, request: Request, who: Principal = Depends(principal)):
    """The same content as the Markdown report, printed by the headless browser."""
    from playwright.async_api import async_playwright

    markdown = await _markdown(request, run_id, who, image_markers=True)
    page_html = findings.render_html(markdown, await _report_images(request, run_id, who))
    async with PDF_EXPORTS, async_playwright() as p:
        browser = await p.chromium.launch(args=["--disable-dev-shm-usage", "--disable-gpu"])
        try:
            page = await browser.new_page()
            await page.set_content(page_html, wait_until="load")
            pdf = await page.pdf(format="A4", margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"},
                                 display_header_footer=True, header_template="<span></span>",
                                 footer_template="<div style='font-size:8px;width:100%;text-align:center'>"
                                                 "<span class='pageNumber'></span> / <span class='totalPages'></span></div>")
        finally:
            await browser.close()
    await audit(request.app.state.store, who, "export.pdf", f"run:{run_id}")
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="report-{run_id}.pdf"'})


@router.patch("/api/runs/{run_id}/findings/{finding_id}/review")
async def review(run_id: str, finding_id: str, body: Review, request: Request, who: Principal = Depends(writer)):
    report = await _report(request, run_id, who)
    if finding_id not in {f["id"] for f in report["findings"]}:
        raise HTTPException(404, "finding not found")
    if body.status == "rejected" and not body.comment.strip():
        raise HTTPException(422, "a reason is required to reject a finding")
    store = request.app.state.store
    previous = (await store.get_reviews(run_id)).get(finding_id)
    # the name shown is the signed-in person's own: a name sent by the client is ignored
    entry = {"status": body.status, "comment": body.comment.strip(), "reviewer": who.name,
             "reviewer_id": who.user_id, "at": time.time()}
    saved = review_log.append(previous, entry)
    await store.save_review(run_id, finding_id, saved)
    await audit(store, who, f"finding.{body.status}", f"run:{run_id}/finding:{finding_id}", body.comment)
    return saved


@router.get("/api/runs/{run_id}/llm-usage")
async def llm_usage(run_id: str, request: Request, who: Principal = Depends(principal)):
    """Tokens, calls and screenshots the run spent, by task; and the screen notes the model wrote."""
    await _run(request, run_id, who)
    record = await request.app.state.store.get_record("llm_usage", run_id)
    if not record:
        return {"sessions": [], "screen_notes": {}}
    return {"sessions": [{k: v for k, v in s.items() if k != "entries"} for s in record["sessions"]],
            "screen_notes": record.get("screen_notes") or {}}


REANALYSIS_STALE_S = 900  # a job that has shown no result after this long belongs to a server that restarted


async def _reanalyse_job(app, who: Principal, run: dict):
    """Runs after the request has been answered. The outcome is recorded for `GET .../reanalysis`."""
    store, run_id = app.state.store, run["id"]
    state = await store.get_record("reanalysis", run_id) or {"id": run_id, "created_at": time.time()}
    try:
        report = await pipeline.reanalyse(store, run, app.state.gateway)
        state.update(status="done", finished_at=time.time(), total_findings=report["total_findings"], error=None)
        await audit(store, who, "run.reanalysed", f"run:{run_id}", f"{report['total_findings']} findings")
    except findings.FindingsError as e:
        state.update(status="failed", finished_at=time.time(), error=str(e)[:300])
    except Exception as e:  # never leave the status at "running"
        log.exception("re-analysis of %s failed", run_id)
        state.update(status="failed", finished_at=time.time(), error=f"{type(e).__name__}: {e}"[:300])
    try:
        await store.save_record("reanalysis", state)
    except Exception:
        log.exception("could not record the result of the re-analysis of %s", run_id)


@router.post("/api/runs/{run_id}/reanalyse", status_code=202)
async def reanalyse(run_id: str, request: Request, who: Principal = Depends(writer)):
    """Write the findings again from the stored evidence (no browser, no new decisions). Runs in the background:
    poll `GET /api/runs/{run_id}/reanalysis`. One at a time per run."""
    run = await _run(request, run_id, who)
    store = request.app.state.store
    if run["status"] != "done":
        raise HTTPException(409, "only a finished run can be analysed again")
    if await store.get_reviews(run_id):
        raise HTTPException(409, "this run has reviewed findings; analysing it again would detach those reviews")
    current = await store.get_record("reanalysis", run_id)
    if current and current["status"] == "running" and time.time() - current["started_at"] < REANALYSIS_STALE_S:
        raise HTTPException(409, "this run is already being analysed again")
    now = time.time()
    state = {"id": run_id, "workspace_id": who.workspace_id, "status": "running", "started_at": now,
             "created_at": (current or {}).get("created_at", now), "by": who.name, "error": None}
    await store.save_record("reanalysis", state)
    jobs = request.app.state.__dict__.setdefault("jobs", set())
    job = asyncio.create_task(_reanalyse_job(request.app, who, run))
    jobs.add(job)  # a reference, so the task is not collected while it runs
    job.add_done_callback(jobs.discard)
    return {"run_id": run_id, "status": "running"}


@router.get("/api/runs/{run_id}/reanalysis")
async def reanalysis_status(run_id: str, request: Request, who: Principal = Depends(principal)):
    await _run(request, run_id, who)
    state = await request.app.state.store.get_record("reanalysis", run_id)
    if not state:
        return {"run_id": run_id, "status": "idle"}
    if state["status"] == "running" and time.time() - state["started_at"] > REANALYSIS_STALE_S:
        return {**state, "status": "failed", "error": "the server restarted before this finished; start it again"}
    return {"run_id": run_id, **{k: v for k, v in state.items() if k in
                                ("status", "started_at", "finished_at", "total_findings", "error", "by")}}


@router.get("/api/runs/{run_id}/metrics")
async def metrics(run_id: str, request: Request, who: Principal = Depends(principal)):
    f = (await _report(request, run_id, who))["findings"]
    summary = (await _run(request, run_id, who))["summary"]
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


# --- network and interaction evidence (M14) ---

async def _persona_runs(request, run_id, who, persona=None) -> list[dict]:
    await _run(request, run_id, who)
    return [p for p in await request.app.state.store.get_persona_runs(run_id) if not persona or p["persona"] == persona]


def interactions(p: dict) -> list[dict]:
    """Click/fill/navigation events with their timing and feedback; one group per step."""
    out = []
    for ev in p["events"]:
        if ev.get("action") in (None, "invalid_decision"):
            continue
        out.append({"event_id": f"{p['persona']}-s{ev['step']}", "interaction_group_id": f"{p['persona']}-s{ev['step']}",
                    "persona": p["persona"], "step": ev["step"], "event_type": ev["action"],
                    "timestamp": ev.get("t_start") or ev.get("at"), "target_name": ev.get("target_name"),
                    "page_url": ev["url"], "result": ev.get("result"), "feedback_ms": ev.get("feedback_ms"),
                    "feedback_window_ms": ev.get("feedback_window_ms"), "control_after": ev.get("control_after"),
                    "screenshot": ev.get("screenshot_after") or ev.get("screenshot")})
    return out


@router.get("/api/runs/{run_id}/network-events")
async def network_events(run_id: str, request: Request, persona: str | None = None, step: int | None = None,
                         who: Principal = Depends(principal)):
    rows = [{**n, "persona": p["persona"]} for p in await _persona_runs(request, run_id, who, persona)
            for n in p.get("network", []) if step is None or n["step"] == step]
    return sorted(rows, key=lambda n: n["t"])


@router.get("/api/runs/{run_id}/interaction-events")
async def interaction_events(run_id: str, request: Request, persona: str | None = None,
                             who: Principal = Depends(principal)):
    return [i for p in await _persona_runs(request, run_id, who, persona) for i in interactions(p)]


@router.get("/api/runs/{run_id}/interactions/{group_id}")
async def interaction(run_id: str, group_id: str, request: Request, who: Principal = Depends(principal)):
    """One click -> requests -> responses -> visible change sequence, in time order."""
    persona, _, step = group_id.rpartition("-s")
    if not step.isdigit():
        raise HTTPException(404, "interaction not found")
    for p in await _persona_runs(request, run_id, who, persona):
        events = {i["step"]: i for i in interactions(p)}
        if int(step) not in events:
            break
        click = events[int(step)]
        sequence = ([{"kind": "action", "t": click["timestamp"], **click}]
                    + [{"kind": "network", **n} for n in p.get("network", []) if n["step"] == int(step)]
                    + [{"kind": "console", **c} for c in p.get("console", []) if c["step"] == int(step)])
        if click["feedback_ms"] is not None and click["timestamp"]:
            sequence.append({"kind": "visible_feedback", "t": click["timestamp"] + click["feedback_ms"],
                             "note": f"page changed {click['feedback_ms']} ms after the action"})
        sequence.sort(key=lambda e: e["t"] or 0)
        return {"group_id": group_id, "persona": persona, "step": int(step), "sequence": sequence,
                "screenshot_url": shot_url(run_id, f"{persona}/{click['screenshot']}") if click["screenshot"] else None}
    raise HTTPException(404, "interaction not found")
