"""Dashboard and analytics endpoints (read only)."""
from fastapi import APIRouter, Depends, Query, Request

from .. import insights
from .auth import Principal, principal

router = APIRouter()
ID = r"^[A-Za-z0-9_-]{1,80}$"


@router.get("/api/dashboard")
async def dashboard(request: Request, project_id: str | None = Query(None, pattern=ID),
                    who: Principal = Depends(principal)):
    return await insights.dashboard(request.app.state.store, who.workspace_id, project_id)


@router.get("/api/analytics")
async def analytics(request: Request, project_id: str | None = Query(None, pattern=ID),
                    journey: str | None = Query(None, pattern=ID), version: str | None = Query(None, max_length=40),
                    persona: str | None = Query(None, pattern=ID),
                    application_id: str | None = Query(None, pattern=ID),
                    who: Principal = Depends(principal)):
    return await insights.analytics(request.app.state.store, who.workspace_id, project_id, journey, version,
                                    persona, application_id)
