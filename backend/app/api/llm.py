"""AI providers: the supported models, each workspace's API keys and its choice of primary providers.

Anyone in the workspace can see which keys exist (masked), their state and the order models are tried in; only an
owner can change them.
"""
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from .. import llm_keys, security
from ..llm import ApiKey, ProviderError, server_keys
from .auth import Principal, Strict, audit, owner, principal

router = APIRouter()
MAX_KEYS = 20  # per provider and workspace
ROLES = ("decide", "analyse", "verify", "write", "persona", "journey")  # the roles the application calls
# the task whose order stands for each kind of request: writing findings from screenshots, and merging them
ROUTES = {"image": "analyse", "text": "write"}
ProviderId = Literal[tuple(llm_keys.PROVIDERS)]


class NewKey(Strict):
    provider: ProviderId
    api_key: str = Field(min_length=10, max_length=300, pattern=r"^[!-~]+$")
    label: str = Field("", max_length=60)


class KeyEdit(Strict):
    enabled: bool | None = None
    label: str | None = Field(None, min_length=1, max_length=60)


class Routing(Strict):
    """The primary provider for each kind of request; null: no preference."""
    image: ProviderId | None = None
    text: ProviderId | None = None


def _public(gateway, record: dict) -> dict:
    key = llm_keys.unseal(record)
    return {"id": record["id"], "source": "workspace", "label": record["label"], "hint": record["hint"],
            "enabled": record["enabled"], "readable": key is not None, "added_by": record["added_by"],
            "created_at": record["created_at"], "state": gateway.key_state(key) if key else None}


def _server_key(gateway, key: ApiKey, number: int, of: int, key_env: str) -> dict:
    """Shown as present only: no characters of a server key leave the server."""
    label = f"Server key {number} ({key_env})" if of > 1 else f"Server key ({key_env})"
    return {"id": None, "source": "server", "label": label, "hint": None, "enabled": True, "readable": True,
            "added_by": None, "created_at": None, "state": gateway.key_state(key)}


async def _record(request: Request, key_id: str, who: Principal) -> dict:
    record = await request.app.state.store.get_record(llm_keys.KIND, key_id)
    if not record or record["workspace_id"] != who.workspace_id:
        raise HTTPException(404, "API key not found")
    return record


def _vision_providers(gateway) -> set[str]:
    return {lane.provider for lane in gateway.lanes.values() if lane.vision}


def _routes(gateway) -> dict[str, dict[str, list[str]]]:
    """Per kind of request, the order lanes are tried under each possible primary ("default": none), so the page
    can show what a choice would do before it is saved."""
    return {kind: {first or "default": [lane.name for lane in gateway.with_keys(
                       gateway.stored, {kind: first} if first else {}).ordered(role, kind == "image")]
                   for first in (None, *llm_keys.PROVIDERS)}
            for kind, role in ROUTES.items()}


@router.get("/api/llm")
async def setup(request: Request, who: Principal = Depends(principal)):
    base, store = request.app.state.gateway, request.app.state.store
    rows = await llm_keys.records(store, who.workspace_id)
    gateway = await llm_keys.gateway_for(store, base, who.workspace_id)
    sees = _vision_providers(base)
    providers = []
    for provider_id, info in llm_keys.PROVIDERS.items():
        keys = [_public(gateway, r) for r in rows if r["provider"] == provider_id]
        server = server_keys(info["key_env"]) if llm_keys.server_keys_allowed(who.workspace_id) else []
        keys += [_server_key(gateway, key, n, len(server), info["key_env"]) for n, key in enumerate(server, 1)]
        providers.append({"id": provider_id, **info, "vision": provider_id in sees, "keys": keys})
    order = list(dict.fromkeys(name for role in ROLES for name in base.roles.get(role, [])))  # preference order
    models = [{"lane": lane.name, "model": lane.model, "provider": lane.provider,
               "vision": lane.vision, "rpm": lane.rpm, "tpm": lane.tpm,
               "roles": [r for r in ROLES if lane.name in base.roles.get(r, [])],
               "ready": bool(gateway.keys_for(lane))} for lane in (base.lanes[n] for n in order)]
    chosen = await llm_keys.primary(store, who.workspace_id)
    return {"can_store": security.has_stable_key(), "providers": providers, "models": models,
            "routing": {kind: chosen.get(kind) for kind in llm_keys.REQUEST_KINDS}, "routes": _routes(gateway)}


@router.put("/api/llm/routing")
async def set_routing(body: Routing, request: Request, who: Principal = Depends(owner)):
    """Choose which provider is tried first for screenshots and for text. The others stay behind it as fallback."""
    store = request.app.state.store
    if body.image and body.image not in _vision_providers(request.app.state.gateway):
        raise HTTPException(400, f"{llm_keys.PROVIDERS[body.image]['name']} has no model that reads screenshots")
    chosen = body.model_dump()
    await llm_keys.save_primary(store, who.workspace_id, chosen)
    await audit(store, who, "llm_routing.changed", "llm_settings",
                f"screenshots: {body.image or 'configured order'}, text: {body.text or 'configured order'}")
    return chosen


@router.post("/api/llm/keys", status_code=201)
async def add_key(body: NewKey, request: Request, who: Principal = Depends(owner)):
    store = request.app.state.store
    if not security.has_stable_key():
        raise HTTPException(400, "set SECRET_KEY on the server before storing API keys")
    mine = [r for r in await llm_keys.records(store, who.workspace_id) if r["provider"] == body.provider]
    if len(mine) >= MAX_KEYS:
        raise HTTPException(400, f"at most {MAX_KEYS} keys per provider; remove one first")
    if any((k := llm_keys.unseal(r)) and k.secret == body.api_key for r in mine):
        raise HTTPException(409, "this API key has already been added")
    taken = {r["label"] for r in mine}
    label = body.label or next(f"Key {n}" for n in range(1, MAX_KEYS + 2) if f"Key {n}" not in taken)
    record = {"id": f"llmkey_{secrets.token_hex(6)}", "workspace_id": who.workspace_id, "provider": body.provider,
              "label": label, "secret_enc": security.encrypt(body.api_key), "hint": security.mask(body.api_key),
              "enabled": True, "added_by": who.name, "created_at": time.time()}
    await store.save_record(llm_keys.KIND, record)
    await audit(store, who, "llm_key.added", f"llm_key:{record['id']}", f"{body.provider}: {label}")
    return _public(request.app.state.gateway, record)


@router.patch("/api/llm/keys/{key_id}")
async def edit_key(key_id: str, body: KeyEdit, request: Request, who: Principal = Depends(owner)):
    store = request.app.state.store
    record = {**await _record(request, key_id, who), **body.model_dump(exclude_none=True)}
    await store.save_record(llm_keys.KIND, record)
    await audit(store, who, "llm_key.changed", f"llm_key:{key_id}",
                f"{record['label']}: {'in use' if record['enabled'] else 'paused'}")
    return _public(request.app.state.gateway, record)


@router.delete("/api/llm/keys/{key_id}", status_code=204)
async def remove_key(key_id: str, request: Request, who: Principal = Depends(owner)):
    store = request.app.state.store
    record = await _record(request, key_id, who)
    await store.delete_record(llm_keys.KIND, key_id)
    await audit(store, who, "llm_key.removed", f"llm_key:{key_id}", f"{record['provider']}: {record['label']}")


@router.post("/api/llm/keys/{key_id}/check")
async def check_key(key_id: str, request: Request, who: Principal = Depends(owner)):
    """Does the provider accept the key, and which supported models can it see? Uses no generation quota."""
    gateway = request.app.state.gateway
    record = await _record(request, key_id, who)
    key = llm_keys.unseal(record)
    if not key:
        raise HTTPException(409, "this stored key cannot be read; remove it and add it again")
    key_env = llm_keys.PROVIDERS[record["provider"]]["key_env"]
    wanted = list(dict.fromkeys(l.model for l in gateway.lanes.values() if l.key_env == key_env))
    try:
        seen = await gateway.check_key(key_env, key)
    except ProviderError as e:
        message = ("The provider rejected this key. Check that it was copied completely and is still active."
                   if e.invalid_key else f"The key could not be checked: {str(e)[:160]}")
        return {"ok": False, "message": message, "available": [], "missing": []}
    available = [m for m in wanted if m in seen]
    return {"ok": bool(available), "available": available, "missing": [m for m in wanted if m not in seen],
            "message": f"Key accepted. It can use {len(available)} of {len(wanted)} supported models."}
