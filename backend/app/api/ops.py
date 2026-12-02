"""Operator endpoints: metrics. Only the service token or an owner of the default (operator's) workspace."""
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse

from .. import metrics, worker
from .auth import DEFAULT_WS, Principal, principal

router = APIRouter()
RUN_STATES = ("queued", "running", "analyzing", "done", "failed", "cancelled")


async def operator(who: Principal = Depends(principal)) -> Principal:
    if not (who.kind == "service" or (who.workspace_id == DEFAULT_WS and who.role == "owner")):
        raise HTTPException(403, "only the server's operator can read metrics")
    return who


@router.get("/api/metrics")
async def read_metrics(request: Request, format: str = "json", _: Principal = Depends(operator)):
    """Requests, latency and runs by state since the server started (runs: the newest 1,000 per state)."""
    store = request.app.state.store
    data = metrics.snapshot()
    data["runs"] = {s: len(await store.list_runs(1000, status=s)) for s in RUN_STATES}
    data["queue_depth"] = data["runs"]["queued"]
    last = worker.LAST_POLL
    data["worker_last_poll_s"] = round(time.time() - last, 1) if last else None
    if format == "prometheus":
        return PlainTextResponse(metrics.prometheus(data), media_type="text/plain; version=0.0.4")
    return data
