"""Projects: group runs by client work. Archiving hides a project; it never deletes history."""
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .auth import Principal, audit, owner, principal, writer, ws_of
from .. import maintenance
from ..store import ACTIVE
from .routes import RUN_ID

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
    for other in await request.app.state.store.list_records("project", workspace_id=who.workspace_id):
        if other["id"] != own_id and other["name"].casefold() == name.casefold():
            raise HTTPException(409, f"a project named '{other['name']}' already exists")


async def _with_counts(request: Request, projects: list[dict], workspace_id: str) -> list[dict]:
    runs = await request.app.state.store.list_runs(1000, workspace_id=workspace_id)
    out = []
    for p in projects:
        mine = [r for r in runs if r["request"].get("project_id") == p["id"]]
        out.append({**p, "run_count": len(mine), "last_run_at": max((r["created_at"] for r in mine), default=None)})
    return out


@router.get("/api/projects")
async def list_projects(request: Request, include_archived: bool = False, who: Principal = Depends(principal)):
    projects = await request.app.state.store.list_records("project", workspace_id=who.workspace_id)
    return await _with_counts(request, [p for p in projects if include_archived or not p["archived"]], who.workspace_id)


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
    return (await _with_counts(request, [await project(request, project_id, who)], who.workspace_id))[0]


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
    return (await _with_counts(request, [record], who.workspace_id))[0]


@router.delete("/api/projects/{project_id}", status_code=204)
async def delete_project(project_id: str, request: Request, delete_runs: bool = False, who: Principal = Depends(owner)):
    """Remove a project and its knowledge items. A project that has runs is only deleted together with them
    (`delete_runs=true`): archive it instead to keep the history out of the way."""
    store = request.app.state.store
    await project(request, project_id, who)
    runs = await store.list_runs(1000, workspace_id=who.workspace_id, project_id=project_id)
    if runs and not delete_runs:
        raise HTTPException(409, f"{len(runs)} runs belong to this project; delete them with it (delete_runs=true) "
                                 "or archive the project instead")
    if any(r["status"] in ACTIVE for r in runs):
        raise HTTPException(409, "a run of this project is still in progress; cancel it first")
    for run in runs:
        await maintenance.delete_run(store, run["id"])
    for item in await store.list_records("knowledge", workspace_id=who.workspace_id):
        if item.get("project_id") == project_id:
            await store.delete_record("knowledge", item["id"])
    for app in await store.list_records("application", workspace_id=who.workspace_id):
        if app.get("project_id") == project_id:  # applications outlive the project they were filed under
            await store.save_record("application", {**app, "project_id": None, "updated_at": time.time()})
    await store.delete_record("project", project_id)
    await audit(store, who, "project.deleted", f"project:{project_id}", f"{len(runs)} runs removed")
