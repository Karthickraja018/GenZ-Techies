"""Quick start's first step: use the application and project that already exist, or add each of them once."""
import asyncio
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .. import security
from .auth import Principal, writer
from .projects import ProjectIn, create_project, project as get_project
from .targets import (ApplicationIn, EnvironmentIn, app_view, application, create_application, preferred_first,
                      site_key)

router = APIRouter()
_adding = asyncio.Lock()  # two clicks at the same moment must not add the same website twice


class TargetIn(BaseModel):
    """A website (a new address or a registered application; neither for the demo shop) and optionally a project
    (an existing one or a name)."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    url: str | None = Field(None, min_length=8, max_length=500)
    application_id: str | None = Field(None, max_length=80)
    environment_id: str | None = Field(None, max_length=40)
    project_id: str | None = Field(None, max_length=80)
    project_name: str | None = Field(None, min_length=1, max_length=80)


async def _project_named(request: Request, who: Principal, name: str) -> dict | None:
    rows = await request.app.state.store.list_records("project", workspace_id=who.workspace_id)
    return next((p for p in rows if p["name"].casefold() == name.casefold()), None)


def _usable(found: dict) -> dict:
    if found["archived"]:
        raise HTTPException(409, f"The project '{found['name']}' is archived. Restore it under Projects, "
                                 "or use another name.")
    return found


async def _application_at(request: Request, who: Principal, url: str) -> tuple[dict, dict] | None:
    """The application and environment already registered for this website."""
    key = site_key(url)
    rows = await request.app.state.store.list_records("application", workspace_id=who.workspace_id)
    hits = [(a, e) for a in preferred_first([a for a in rows if not a.get("merged_into")])
            for e in a["environments"] if site_key(e["base_url"]) == key]
    active = next((hit for hit in hits if not hit[0]["archived"]), None)
    if hits and not active:
        raise HTTPException(409, f"This website is registered as '{hits[0][0]['name']}', which is archived. "
                                 "Restore it under Applications to test it again.")
    return active


async def _open(url: str):
    check = await security.preflight(url)
    if not check["ok"]:
        raise HTTPException(400, f"We could not open {url}: {check.get('reason') or 'no answer'}. "
                                 "Check the address and try again.")


def _name_for(url: str) -> str:
    parts = urlsplit(url)
    return f"{(parts.hostname or 'My website').removeprefix('www.')}{parts.path.rstrip('/')}"[:80]


@router.post("/api/quick-start/target")
async def target(body: TargetIn, request: Request, who: Principal = Depends(writer)):
    """Everything is checked before anything is added, so a wrong address leaves no record behind."""
    if body.url and body.application_id:
        raise HTTPException(400, "give a website address or a registered application, not both")
    if body.project_id and body.project_name:
        raise HTTPException(400, "choose an existing project or name a new one, not both")

    project = None
    if body.project_id:
        project = _usable(await get_project(request, body.project_id, who))
    elif body.project_name:
        found = await _project_named(request, who, body.project_name)
        project = _usable(found) if found else None

    app = env = None
    url = body.url.rstrip("/") if body.url else None
    if body.application_id:
        app = await application(request, who, body.application_id)
        if app["archived"]:
            raise HTTPException(400, "this application is archived")
        env = next((e for e in app["environments"] if e["id"] == body.environment_id), None) \
            if body.environment_id else app["environments"][0]
        if not env:
            raise HTTPException(404, "environment not found")
        await _open(env["base_url"])
    elif url:
        try:
            security.check_url_shape(url)
        except security.UnsafeURL as e:
            raise HTTPException(400, str(e))
        hit = await _application_at(request, who, url)
        if hit:
            app, env = hit
        await _open(env["base_url"] if env else url)

    created = {"application": False, "project": False}
    async with _adding:
        if body.project_name and not project:
            found = await _project_named(request, who, body.project_name)
            project = _usable(found) if found else await create_project(
                ProjectIn(name=body.project_name), request, who)
            created["project"] = not found
        if url and not app:
            hit = await _application_at(request, who, url)
            if hit:
                app, env = hit
            else:
                app = await create_application(ApplicationIn(
                    name=_name_for(url), project_id=project["id"] if project else None,
                    description="Added with Quick start",
                    environments=[EnvironmentIn(name="Default", base_url=url)]), request, who)
                env = app["environments"][0]
                created["application"] = True

    return {"application": app_view(app) if app else None, "environment_id": env["id"] if env else None,
            "project": project, "created": created}
