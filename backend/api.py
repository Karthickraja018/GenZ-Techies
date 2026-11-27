"""PersonaPilot API.  Run:  uvicorn api:app --port 8000   (from backend/)

Also serves the demo shop at /shop/v1 (and /shop/v2 when it exists) so one server is enough.
Runs live on disk under runs/<run_id>/ (events, screenshots, findings.json, reviews.json, status.json).
"""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

HERE = Path(__file__).parent
RUNS = HERE / "runs"
SHOP = HERE.parent / "demo-shop"
RUNS.mkdir(exist_ok=True)
PORT = 8000
_lock = threading.Lock()

app = FastAPI(title="PersonaPilot API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])
app.mount("/screenshots", StaticFiles(directory=RUNS), name="screenshots")
for _v in ("v1", "v2"):
    if (SHOP / _v).exists():
        app.mount(f"/shop/{_v}", StaticFiles(directory=SHOP / _v, html=True), name=f"shop-{_v}")


# ---------- helpers ----------
def _read(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _write(path: Path, data):
    with _lock:
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _run_dir(run_id: str) -> Path:
    d = (RUNS / run_id).resolve()
    if RUNS.resolve() not in d.parents or not d.is_dir():  # blocks path traversal
        raise HTTPException(404, "run not found")
    return d


def _status(d: Path) -> dict:
    return _read(d / "status.json", {"status": "done" if (d / "summary.json").exists() else "unknown"})


def _findings(d: Path) -> dict:
    rep = _read(d / "findings.json")
    if rep is None:
        raise HTTPException(404, "no findings for this run yet")
    reviews = _read(d / "reviews.json", {})
    for f in rep["findings"]:
        r = reviews.get(f["id"])
        f["review_status"] = r["status"] if r else "pending"
        f["review_comment"] = r["comment"] if r else ""
    return rep


# ---------- models ----------
class StartRun(BaseModel):
    journey: Literal["register", "buy"] = "buy"
    personas: list[str] = Field(default_factory=lambda: ["first_time", "low_vision", "impatient"])
    decider: Literal["mock", "gemini"] = "gemini"
    version: Literal["v1", "v2"] = "v1"


class Review(BaseModel):
    status: Literal["accepted", "rejected", "pending"]
    comment: str = Field("", max_length=1000)
    reviewer: str = Field("ux-lead", max_length=60)


# ---------- reference data ----------
@app.get("/api/personas")
def personas():
    return _read(HERE / "agent/personas.json")


@app.get("/api/journeys")
def journeys():
    return _read(HERE / "agent/journeys.json")


# ---------- runs ----------
def _execute_run(run_id: str, req: StartRun):
    d = RUNS / run_id
    status = {"status": "running", "started_at": time.time(), "request": req.model_dump()}
    _write(d / "status.json", status)
    base = f"http://localhost:{PORT}/shop/{req.version}"
    try:
        cmd = [sys.executable, "run_agent.py", "--journey", req.journey, "--personas", ",".join(req.personas),
               "--decider", req.decider, "--base-url", base, "--out-name", run_id]
        p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=1500)
        if p.returncode != 0:
            raise RuntimeError(p.stderr[-400:])
        _write(d / "status.json", {**status, "status": "analyzing"})
        cmd = [sys.executable, "analyze.py", str(d)] + (["--no-llm"] if req.decider == "mock" else [])
        p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=600)
        if p.returncode != 0:
            raise RuntimeError(p.stderr[-400:])
        _write(d / "status.json", {**status, "status": "done", "finished_at": time.time()})
    except Exception as e:
        _write(d / "status.json", {**status, "status": "failed", "error": str(e)[:400]})


@app.post("/api/runs", status_code=202)
def start_run(req: StartRun):
    if not (SHOP / req.version).exists():
        raise HTTPException(400, f"demo shop {req.version} does not exist")
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{req.journey}-{req.version}"
    (RUNS / run_id).mkdir(parents=True)
    threading.Thread(target=_execute_run, args=(run_id, req), daemon=True).start()
    return {"run_id": run_id, "status": "running"}


@app.get("/api/runs")
def list_runs():
    out = []
    for d in sorted((x for x in RUNS.iterdir() if x.is_dir()), reverse=True):
        summary = _read(d / "summary.json", [])
        rep = _read(d / "findings.json")
        out.append({"run_id": d.name, **_status(d), "personas": [s["persona"] for s in summary],
                    "completed": sum(1 for s in summary if s["outcome"] == "completed"),
                    "findings": rep["total_findings"] if rep else None})
    return out


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    d = _run_dir(run_id)
    return {"run_id": run_id, **_status(d), "summary": _read(d / "summary.json", [])}


@app.get("/api/runs/{run_id}/replay")
def replay(run_id: str, persona: str | None = None):
    """Step-by-step timeline per persona, with screenshot URLs."""
    d = _run_dir(run_id)
    out = []
    for f in sorted(d.glob("*/events.json")):
        r = _read(f)
        if persona and r["persona"] != persona:
            continue
        for ev in r["events"]:
            if ev.get("screenshot"):
                ev["screenshot_url"] = f"/screenshots/{run_id}/{r['persona']}/{ev['screenshot']}"
        out.append({k: r[k] for k in ("persona", "journey", "outcome", "reason", "steps", "duration_s")} | {"events": r["events"]})
    return out


@app.get("/api/runs/{run_id}/findings")
def run_findings(run_id: str, min_priority: float = 0, status: str | None = None):
    rep = _findings(_run_dir(run_id))
    rep["findings"] = [f for f in rep["findings"] if f["priority"] >= min_priority and (not status or f["review_status"] == status)]
    for f in rep["findings"]:
        for e in f["evidence"]:
            if e.get("screenshot"):
                e["screenshot_url"] = f"/screenshots/{run_id}/{e['screenshot']}"
    return rep


@app.patch("/api/runs/{run_id}/findings/{finding_id}/review")
def review(run_id: str, finding_id: str, body: Review):
    d = _run_dir(run_id)
    rep = _findings(d)
    if finding_id not in {f["id"] for f in rep["findings"]}:
        raise HTTPException(404, "finding not found")
    reviews = _read(d / "reviews.json", {})
    reviews[finding_id] = {**body.model_dump(), "at": time.time()}
    _write(d / "reviews.json", reviews)
    return reviews[finding_id]


@app.get("/api/runs/{run_id}/metrics")
def metrics(run_id: str):
    d = _run_dir(run_id)
    summary = _read(d / "summary.json", [])
    f = _findings(d)["findings"]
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
