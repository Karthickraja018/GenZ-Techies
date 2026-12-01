"""AI providers: the supported models, and each workspace's API keys.

Anyone in the workspace can see which keys exist (masked) and their state; only an owner can change them.
"""
import os
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from .. import llm_keys, security
from ..llm import ApiKey, ProviderError
from .auth import Principal, Strict, audit, owner, principal

router = APIRouter()
MAX_KEYS = 10  # per provider and workspace
ROLES = ("decide", "analyse", "verify", "write", "persona")  # the roles the application calls


class NewKey(Strict):
    provider: Literal["gemini", "groq"]
    api_key: str = Field(min_length=10, max_length=300, pattern=r"^[!-~]+$")
    label: str = Field("", max_length=60)


class KeyEdit(Strict):
    enabled: bool | None = None
    label: str | None = Field(None, min_length=1, max_length=60)


def _public(gateway, record: dict) -> dict:
    key = llm_keys.unseal(record)
    return {"id": record["id"], "source": "workspace", "label": record["label"], "hint": record["hint"],
            "enabled": record["enabled"], "readable": key is not None, "added_by": record["added_by"],
            "created_at": record["created_at"], "state": gateway.key_state(key) if key else None}


async def _record(request: Request, key_id: str, who: Principal) -> dict:
    record = await request.app.state.store.get_record(llm_keys.KIND, key_id)
    if not record or record["workspace_id"] != who.workspace_id:
        raise HTTPException(404, "API key not found")
    return record


@router.get("/api/llm")
async def setup(request: Request, who: Principal = Depends(principal)):
    base, store = request.app.state.gateway, request.app.state.store
    rows = await llm_keys.records(store, who.workspace_id)
    gateway = await llm_keys.gateway_for(store, base, who.workspace_id)
    providers = []
    for provider_id, info in llm_keys.PROVIDERS.items():
        keys = [_public(gateway, r) for r in rows if r["provider"] == provider_id]
        server = os.environ.get(info["key_env"])
        if server:  # shown as present only: no characters of the server's key leave the server
            keys.append({"id": None, "source": "server", "label": f"Server key ({info['key_env']})", "hint": None,
                         "enabled": True, "readable": True, "added_by": None, "created_at": None,
                         "state": gateway.key_state(ApiKey(server))})
        providers.append({"id": provider_id, **info, "keys": keys})
    provider_of = {info["key_env"]: provider_id for provider_id, info in llm_keys.PROVIDERS.items()}
    order = list(dict.fromkeys(name for role in ROLES for name in base.roles.get(role, [])))  # preference order
    models = [{"lane": lane.name, "model": lane.model, "provider": provider_of.get(lane.key_env),
               "vision": lane.vision, "rpm": lane.rpm, "tpm": lane.tpm,
               "roles": [r for r in ROLES if lane.name in base.roles.get(r, [])],
               "ready": bool(gateway.keys_for(lane))} for lane in (base.lanes[n] for n in order)]
    return {"can_store": security.has_stable_key(), "providers": providers, "models": models}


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
