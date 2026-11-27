"""Projects: group runs by client work. Archiving hides a project; it never deletes history."""
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .auth import Principal, audit, principal, writer, ws_of
from .routes import RUN_ID, run_workspace

router = APIRouter()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProjectIn(Strict):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=600)
    client_label: str = Field("", max_length=80)


class ProjectPatch(Strict):
    name: str | None = Field(None, min_length=1, max_length=80)
    description: str | None = Field(None, max_length=600)
    client_label: str | None = Field(None, max_length=80)
    archived: bool | None = None


async def project(request: Request, project_id: str, who: Principal) -> dict:
    store = request.app.state.store
    found = await store.get_record("project", project_id) if RUN_ID.fullmatch(project_id) else None
    if not found or ws_of(found) != who.workspace_id:
        raise HTTPException(404, "project not found")
    return found


async def _reject_duplicate(request: Request, who: Principal, name: str, own_id: str | None = None):
    for other in await request.app.state.store.list_records("project"):
        if ws_of(other) == who.workspace_id and other["id"] != own_id and other["name"].casefold() == name.casefold():
            raise HTTPException(409, f"a project named '{other['name']}' already exists")


async def _with_counts(request: Request, projects: list[dict]) -> list[dict]:
    runs = await request.app.state.store.list_runs(1000)
    out = []
    for p in projects:
        mine = [r for r in runs if r["request"].get("project_id") == p["id"] and run_workspace(r) == ws_of(p)]
        out.append({**p, "run_count": len(mine), "last_run_at": max((r["created_at"] for r in mine), default=None)})
    return out


@router.get("/api/projects")
async def list_projects(request: Request, include_archived: bool = False, who: Principal = Depends(principal)):
    projects = [p for p in await request.app.state.store.list_records("project") if ws_of(p) == who.workspace_id]
    return await _with_counts(request, [p for p in projects if include_archived or not p["archived"]])


@router.post("/api/projects", status_code=201)
async def create_project(body: ProjectIn, request: Request, who: Principal = Depends(writer)):
    await _reject_duplicate(request, who, body.name)
    now = time.time()
    record = {"id": f"prj_{secrets.token_hex(5)}", "workspace_id": who.workspace_id, **body.model_dump(),
              "archived": False, "created_at": now, "updated_at": now}
    await request.app.state.store.save_record("project", record)
    await audit(request.app.state.store, who, "project.created", f"project:{record['id']}", body.name)
    return {**record, "run_count": 0, "last_run_at": None}


@router.get("/api/projects/{project_id}")
async def get_project(project_id: str, request: Request, who: Principal = Depends(principal)):
    return (await _with_counts(request, [await project(request, project_id, who)]))[0]


@router.patch("/api/projects/{project_id}")
async def edit_project(project_id: str, body: ProjectPatch, request: Request, who: Principal = Depends(writer)):
    record = await project(request, project_id, who)
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(400, "nothing to change")
    if "name" in changes:
        await _reject_duplicate(request, who, changes["name"], project_id)
    record = {**record, **changes, "updated_at": time.time()}
    await request.app.state.store.save_record("project", record)
    action = ("project.archived" if changes.get("archived") else "project.restored") if "archived" in changes \
        else "project.updated"
    await audit(request.app.state.store, who, action, f"project:{project_id}", ", ".join(changes))
    return (await _with_counts(request, [record]))[0]
