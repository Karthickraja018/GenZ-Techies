"""Registered applications (environments with base URLs) and journeys (built-in and custom, versioned).

Every base URL passes the server-side request forgery checks in `security`; nothing here stores secrets.
"""
import re
import secrets
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .. import config, security
from .auth import Principal, audit, principal, writer, ws_of

router = APIRouter()
ID = r"^[A-Za-z0-9_-]{1,80}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


HOST = r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$"
ENV_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")


class EnvironmentIn(Strict):
    name: str = Field(min_length=1, max_length=40)
    base_url: str = Field(min_length=8, max_length=500)
    # Other host names the participant may visit (e.g. a sign-in or payment domain). Any other site ends the session.
    allowed_hosts: list[Annotated[str, Field(pattern=HOST)]] = Field(default_factory=list, max_length=10)

    @field_validator("base_url")
    @classmethod
    def _url(cls, v):
        try:
            security.check_url_shape(v)
        except security.UnsafeURL as e:
            raise ValueError(str(e))
        return v.rstrip("/")


class ApplicationIn(Strict):
    name: str = Field(min_length=1, max_length=80)
    project_id: str | None = Field(None, pattern=ID)
    description: str = Field("", max_length=600)
    environments: list[EnvironmentIn] = Field(min_length=1, max_length=6)


class ApplicationPatch(Strict):
    name: str | None = Field(None, min_length=1, max_length=80)
    description: str | None = Field(None, max_length=600)
    environments: list[EnvironmentIn] | None = Field(None, min_length=1, max_length=6)
    archived: bool | None = None


class Success(Strict):
    url_contains: str = Field(min_length=1, max_length=200)
    text_contains: str = Field("", max_length=200)
    selector: str = Field("", max_length=200)


class JourneyIn(Strict):
    name: str = Field(min_length=1, max_length=80)
    application_id: str = Field(pattern=ID)
    goal: str = Field(min_length=5, max_length=500)
    start_path: str = Field("", max_length=300)
    success: Success
    test_data: dict[str, str] = Field(default_factory=dict, max_length=12)
    max_steps: int = Field(30, ge=1, le=60)
    expected_max_pages: int | None = Field(None, ge=1, le=50)
    reference_actions: int | None = Field(None, ge=1, le=100)
    direct_path: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("start_path")
    @classmethod
    def _relative(cls, v):
        if "://" in v or v.startswith("//"):
            raise ValueError("give a path relative to the environment's base URL, e.g. 'login' or 'shop/cart'")
        return v.lstrip("/")

    @field_validator("test_data")
    @classmethod
    def _values(cls, v):
        if any(len(k) > 40 or len(x) > 200 for k, x in v.items()):
            raise ValueError("test data keys are limited to 40 characters and values to 200")
        return v


class JourneyEdit(JourneyIn):
    change_reason: str = Field(min_length=1, max_length=300)
    expected_version: int = Field(ge=1)


class JourneyStatus(Strict):
    active: bool


def builtin_journeys() -> list[dict]:
    return [{**j, "source": "builtin", "version": 1, "active": True, "application_id": "demo-shop",
             "max_steps": 60} for j in config.journeys().values()]


async def _record(request: Request, who: Principal, kind: str, record_id: str, label: str) -> dict:
    store = request.app.state.store
    record = await store.get_record(kind, record_id) if len(record_id) <= 80 else None
    if not record or ws_of(record) != who.workspace_id:
        raise HTTPException(404, f"{label} not found")
    return record


async def application(request: Request, who: Principal, app_id: str) -> dict:
    return await _record(request, who, "application", app_id, "application")


async def resolve_journey(request: Request, who: Principal, journey_id: str) -> dict:
    """The exact journey definition a run will use (snapshotted into the run)."""
    builtin = next((j for j in builtin_journeys() if j["id"] == journey_id), None)
    if builtin:
        return builtin
    record = await _record(request, who, "journey", journey_id, "journey")
    return {**record["versions"][-1], "id": record["id"], "source": "custom", "active": record["active"],
            "application_id": record["application_id"], "version": record["current_version"]}


def _journey_view(record: dict) -> dict:
    current = record["versions"][-1]
    return {**current, "id": record["id"], "source": "custom", "application_id": record["application_id"],
            "active": record["active"], "version": record["current_version"], "created_at": record["created_at"],
            "updated_at": record["updated_at"], "versions": len(record["versions"])}


# --- applications ---

@router.get("/api/applications")
async def list_applications(request: Request, include_archived: bool = False, project_id: str | None = None,
                            who: Principal = Depends(principal)):
    rows = [a for a in await request.app.state.store.list_records("application", workspace_id=who.workspace_id)
            if (include_archived or not a["archived"]) and (not project_id or a["project_id"] == project_id)]
    return rows


async def _check_project(request: Request, who: Principal, project_id: str | None):
    if project_id:
        await _record(request, who, "project", project_id, "project")


def _envs(environments: list[EnvironmentIn], existing: list[dict] | None = None) -> list[dict]:
    """Environments keep their id when renamed to the same name; new ones get a generated id (a name may contain
    characters that cannot sit in a URL, and two names can look alike)."""
    names = [e.name.casefold() for e in environments]
    if len(set(names)) != len(names):
        raise HTTPException(400, "environment names must be different")
    known = {e["name"].casefold(): e["id"] for e in existing or [] if ENV_ID.fullmatch(e.get("id", ""))}
    out, used = [], set()
    for e in environments:
        env_id = known.get(e.name.casefold())
        if not env_id or env_id in used:  # new, or an old name-derived id that two environments shared
            env_id = f"env_{secrets.token_hex(4)}"
        used.add(env_id)
        out.append({"id": env_id, "name": e.name, "base_url": e.base_url,
                    "allowed_hosts": list(dict.fromkeys(h.lower() for h in e.allowed_hosts))})
    return out


@router.post("/api/applications", status_code=201)
async def create_application(body: ApplicationIn, request: Request, who: Principal = Depends(writer)):
    await _check_project(request, who, body.project_id)
    now = time.time()
    app = {"id": f"app_{secrets.token_hex(5)}", "workspace_id": who.workspace_id, "name": body.name,
           "project_id": body.project_id, "description": body.description, "environments": _envs(body.environments),
           "archived": False, "created_at": now, "updated_at": now}
    await request.app.state.store.save_record("application", app)
    await audit(request.app.state.store, who, "application.created", f"application:{app['id']}", body.name)
    return app


@router.get("/api/applications/{app_id}")
async def get_application(app_id: str, request: Request, who: Principal = Depends(principal)):
    return await application(request, who, app_id)


@router.patch("/api/applications/{app_id}")
async def edit_application(app_id: str, body: ApplicationPatch, request: Request, who: Principal = Depends(writer)):
    app = await application(request, who, app_id)
    changes = body.model_dump(exclude_none=True, exclude={"environments"})
    if body.environments is not None:
        changes["environments"] = _envs(body.environments, app["environments"])
    if not changes:
        raise HTTPException(400, "nothing to change")
    app = {**app, **changes, "updated_at": time.time()}
    await request.app.state.store.save_record("application", app)
    await audit(request.app.state.store, who, "application.updated", f"application:{app_id}", ", ".join(changes))
    return app


@router.post("/api/applications/{app_id}/environments/{env_id}/check")
async def check_environment(app_id: str, env_id: str, request: Request, path: str = "",
                            who: Principal = Depends(principal)):
    """Reachability before a run, so an unreachable site never becomes a UX finding."""
    app = await application(request, who, app_id)
    env = next((e for e in app["environments"] if e["id"] == env_id), None)
    if not env:
        raise HTTPException(404, "environment not found")
    return await security.preflight(f"{env['base_url']}/{path.lstrip('/')}")


# --- journeys ---

@router.get("/api/journeys")
async def journeys(request: Request, application_id: str | None = None, include_inactive: bool = False,
                   who: Principal = Depends(principal)):
    custom = [_journey_view(r) for r in await request.app.state.store.list_records("journey",
                                                                                    workspace_id=who.workspace_id)]
    rows = builtin_journeys() + custom
    return [j for j in rows if (include_inactive or j["active"])
            and (not application_id or j["application_id"] == application_id)]


async def _journey_record(request, who, journey_id) -> dict:
    if any(j["id"] == journey_id for j in builtin_journeys()):
        raise HTTPException(400, "built-in journeys cannot be changed; duplicate one instead")
    return await _record(request, who, "journey", journey_id, "journey")


def _definition(body: JourneyIn) -> dict:
    return body.model_dump(exclude={"application_id", "change_reason", "expected_version"})


@router.post("/api/journeys", status_code=201)
async def create_journey(body: JourneyIn, request: Request, who: Principal = Depends(writer)):
    await application(request, who, body.application_id)
    now = time.time()
    record = {"id": f"jrn_{secrets.token_hex(5)}", "workspace_id": who.workspace_id,
              "application_id": body.application_id, "active": True, "current_version": 1,
              "versions": [{**_definition(body), "version": 1, "change_reason": "created", "created_at": now,
                            "created_by": who.name}], "created_at": now, "updated_at": now}
    await request.app.state.store.save_record("journey", record)
    await audit(request.app.state.store, who, "journey.created", f"journey:{record['id']}", body.name)
    return _journey_view(record)


@router.get("/api/journeys/{journey_id}")
async def get_journey(journey_id: str, request: Request, who: Principal = Depends(principal)):
    builtin = next((j for j in builtin_journeys() if j["id"] == journey_id), None)
    if builtin:
        return {**builtin, "history": [{"version": 1, "change_reason": "built in", "created_at": 0}]}
    record = await _record(request, who, "journey", journey_id, "journey")
    return {**_journey_view(record), "history": record["versions"]}


@router.patch("/api/journeys/{journey_id}")
async def edit_journey(journey_id: str, body: JourneyEdit, request: Request, who: Principal = Depends(writer)):
    """Appends a version; runs keep the version they used."""
    record = await _journey_record(request, who, journey_id)
    if body.application_id != record["application_id"]:
        raise HTTPException(400, "a journey cannot move to another application; duplicate it instead")
    if record["current_version"] != body.expected_version:
        raise HTTPException(409, "the journey changed since you opened it; reload")
    now = time.time()
    record["current_version"] += 1
    record["versions"].append({**_definition(body), "version": record["current_version"],
                               "change_reason": body.change_reason, "created_at": now, "created_by": who.name})
    record["updated_at"] = now
    await request.app.state.store.save_record("journey", record)
    await audit(request.app.state.store, who, "journey.versioned", f"journey:{journey_id}", body.change_reason)
    return _journey_view(record)


@router.post("/api/journeys/{journey_id}/status")
async def journey_status(journey_id: str, body: JourneyStatus, request: Request, who: Principal = Depends(writer)):
    record = await _journey_record(request, who, journey_id)
    record = {**record, "active": body.active, "updated_at": time.time()}
    await request.app.state.store.save_record("journey", record)
    await audit(request.app.state.store, who, "journey.activated" if body.active else "journey.deactivated",
                f"journey:{journey_id}")
    return _journey_view(record)


@router.post("/api/journeys/{journey_id}/duplicate", status_code=201)
async def duplicate_journey(journey_id: str, request: Request, application_id: str | None = None,
                            who: Principal = Depends(writer)):
    source = await resolve_journey(request, who, journey_id)
    target_app = application_id or source["application_id"]
    if target_app == "demo-shop":
        raise HTTPException(400, "choose a registered application for the copy")
    await application(request, who, target_app)
    fields = {k: source[k] for k in ("goal", "start_path", "test_data", "direct_path") if k in source}
    success = {"url_contains": source["success"]["url_contains"],
               "text_contains": source["success"].get("text_contains", ""),
               "selector": source["success"].get("selector", "")}
    body = JourneyIn(name=f"{source['name']} (copy)"[:80], application_id=target_app, success=success,
                     max_steps=source.get("max_steps", 30), expected_max_pages=source.get("expected_max_pages"),
                     reference_actions=source.get("reference_actions"), **fields)
    return await create_journey(body, request, who)


def start_url(base_url: str, journey: dict) -> str:
    return f"{base_url.rstrip('/')}/{journey['start_path']}"
