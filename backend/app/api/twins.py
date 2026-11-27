"""Digital twin, validation, evolution and comparison endpoints."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request

from ..behaviour import compare, evolution, memory, registry
from ..behaviour.models import CreateTwin, ProposalDecision, ValidateObservation
from .routes import RUN_ID, _run, require_token

router = APIRouter()


async def _twin(request: Request, twin_id: str) -> dict:
    store = request.app.state.store
    twin = None
    if RUN_ID.fullmatch(twin_id):
        twin = await store.get_twin(twin_id)
        if twin is None and twin_id in registry.PRESET_NAMES:  # e.g. the migration was applied after startup
            await registry.ensure_presets(store)
            twin = await store.get_twin(twin_id)
    if twin is None:
        raise HTTPException(404, "twin not found")
    return twin


def _with_urls(observation: dict) -> dict:
    run_id = observation["run_id"]
    return {**observation, "evidence_urls": [f"/screenshots/{run_id}/{ref}" for ref in observation["evidence"]]}


@router.get("/api/twins")
async def list_twins(request: Request):
    await registry.ensure_presets(request.app.state.store)
    return await request.app.state.store.list_twins()


@router.post("/api/twins", status_code=201, dependencies=[Depends(require_token)])
async def create_twin(body: CreateTwin, request: Request):
    store = request.app.state.store
    await registry.ensure_presets(store)  # so preset ids cannot be taken first
    twin = await registry.create(store, body.profile, body.id)
    if twin is None:
        raise HTTPException(409, "a twin with this id already exists")
    return twin


@router.get("/api/twins/{twin_id}")
async def get_twin(twin_id: str, request: Request):
    return await _twin(request, twin_id)


@router.get("/api/twins/{twin_id}/versions")
async def versions(twin_id: str, request: Request):
    await _twin(request, twin_id)
    return await request.app.state.store.get_twin_versions(twin_id)


@router.get("/api/twins/{twin_id}/history")
async def history(twin_id: str, request: Request,
                  status: Literal["pending", "accepted", "rejected"] | None = None, run_id: str | None = None):
    await _twin(request, twin_id)
    rows = await request.app.state.store.list_observations(twin_id)
    return [_with_urls(o) for o in sorted(rows, key=lambda o: (-o["created_at"], o["id"]))
            if (not status or o["validation_status"] == status) and (not run_id or o["run_id"] == run_id)]


@router.get("/api/twins/{twin_id}/metrics")
async def twin_metrics(twin_id: str, request: Request):
    await _twin(request, twin_id)
    rows = await request.app.state.store.list_twin_metrics(twin_id)
    return sorted(rows, key=lambda r: -r["created_at"])


@router.post("/api/twins/{twin_id}/observations/{observation_id}/validate",
             dependencies=[Depends(require_token)])
async def validate_observation(twin_id: str, observation_id: str, body: ValidateObservation, request: Request):
    await _twin(request, twin_id)
    observation = await memory.validate(request.app.state.store, twin_id, observation_id, body.decision,
                                        body.reason, body.reviewer)
    if observation is None:
        raise HTTPException(404, "observation not found")
    return _with_urls(observation)


@router.get("/api/twins/{twin_id}/proposals")
async def proposals(twin_id: str, request: Request):
    return await evolution.list_proposals(request.app.state.store, await _twin(request, twin_id))


@router.post("/api/twins/{twin_id}/proposals/{proposal_id}/decision", dependencies=[Depends(require_token)])
async def decide_proposal(twin_id: str, proposal_id: str, body: ProposalDecision, request: Request):
    twin = await _twin(request, twin_id)
    status, proposal = await evolution.decide(request.app.state.store, twin, proposal_id, body.decision,
                                              body.reason, body.reviewer)
    if status == "not_found":
        raise HTTPException(404, "no such pending proposal (the twin or its evidence may have changed)")
    if status == "conflict":
        raise HTTPException(409, "already decided, or the twin changed; reload the proposals")
    return proposal


@router.get("/api/runs/{run_a}/compare/{run_b}")
async def compare_runs(run_a: str, run_b: str, request: Request):
    a, b = await _run(request, run_a), await _run(request, run_b)
    if a["status"] != "done" or b["status"] != "done":
        raise HTTPException(409, "both runs must be finished")
    return await compare.compare(request.app.state.store, a, b)
