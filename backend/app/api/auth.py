"""Accounts, sessions, workspaces, invitations and the audit log.

Every data endpoint depends on `principal`: a signed-in user acting in one workspace (header
`X-Workspace`, default: their first). The optional RUN_TOKEN (header `X-Run-Token`) remains as a
service credential for scripts and acts as owner of the default workspace.

Roles: owner (settings, members, integrations), member (everything else), viewer (read only).
"""
import asyncio
import os
import re
import secrets
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from .. import security

router = APIRouter()
DEFAULT_WS = "default"
ROLES = ("viewer", "member", "owner")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
_failures: dict[str, list[float]] = defaultdict(list)


@dataclass
class Principal:
    user_id: str
    name: str
    workspace_id: str
    role: str
    kind: str = "user"

    @property
    def actor(self) -> dict:
        return {"id": self.user_id, "name": self.name}


def ws_of(record: dict | None) -> str:
    """Records created before workspaces existed belong to the default workspace."""
    return (record or {}).get("workspace_id") or DEFAULT_WS


async def audit(store, who: Principal | None, action: str, resource: str, detail: str = "",
                workspace_id: str | None = None):
    """Who did what to which record. Never contains secrets, passwords or tokens."""
    now = time.time()
    await store.save_record("audit", {
        "id": f"evt_{int(now * 1000)}_{secrets.token_hex(3)}", "created_at": now,
        "workspace_id": workspace_id or (who.workspace_id if who else DEFAULT_WS),
        "actor": who.actor if who else {"id": "system", "name": "system"},
        "action": action, "resource": resource, "detail": detail[:300]})


async def _workspaces_of(store, user_id: str) -> list[tuple[dict, str]]:
    out = []
    for ws in await store.list_records("workspace"):
        role = next((m["role"] for m in ws["members"] if m["user_id"] == user_id), None)
        if role:
            out.append((ws, role))
    return out


async def principal(request: Request, authorization: str = Header(""), x_run_token: str = Header(""),
                    x_workspace: str = Header("")) -> Principal:
    store = request.app.state.store
    expected = os.environ.get("RUN_TOKEN")
    if expected and x_run_token and secrets.compare_digest(x_run_token.encode(), expected.encode()):
        return Principal("service", "service token", DEFAULT_WS, "owner", "service")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "sign in required")
    session = await store.get_record("session", security.token_id(token))
    if not session or session["expires_at"] < time.time():
        raise HTTPException(401, "your session has expired; sign in again")
    user, memberships = await asyncio.gather(store.get_record("user", session["user_id"]),
                                             _workspaces_of(store, session["user_id"]))
    if not user:
        raise HTTPException(401, "account not found")
    if not memberships:
        raise HTTPException(403, "you are not a member of any workspace")
    chosen = next(((ws, role) for ws, role in memberships if ws["id"] == x_workspace), None) if x_workspace else None
    if x_workspace and not chosen:
        raise HTTPException(403, "you are not a member of that workspace")
    ws, role = chosen or memberships[0]
    return Principal(user["id"], user["name"], ws["id"], role)


async def writer(who: Principal = Depends(principal)) -> Principal:
    if who.role == "viewer":
        raise HTTPException(403, "viewers cannot make changes")
    return who


async def owner(who: Principal = Depends(principal)) -> Principal:
    if who.role != "owner":
        raise HTTPException(403, "only a workspace owner can do this")
    return who


# --- accounts ---

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Register(Strict):
    email: str = Field(pattern=EMAIL.pattern, max_length=254)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(min_length=1, max_length=60)
    workspace_name: str = Field("", max_length=80)
    invite_code: str = Field("", max_length=100)


class Login(Strict):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class ProfileEdit(Strict):
    name: str | None = Field(None, min_length=1, max_length=60)
    new_password: str | None = Field(None, min_length=8, max_length=200)
    current_password: str = Field("", max_length=200)


async def _user_by_email(store, email: str) -> dict | None:
    return next((u for u in await store.list_records("user") if u["email"] == email.lower()), None)


async def _session_for(store, user: dict) -> dict:
    token = security.new_token()
    now = time.time()
    await store.save_record("session", {"id": security.token_id(token), "user_id": user["id"], "created_at": now,
                                        "expires_at": now + security.SESSION_TTL_S})
    return {"token": token, "expires_at": now + security.SESSION_TTL_S, **await _me(store, user)}


async def _me(store, user: dict) -> dict:
    return {"user": {k: user[k] for k in ("id", "email", "name", "created_at")},
            "workspaces": [{"id": ws["id"], "name": ws["name"], "role": role}
                           for ws, role in await _workspaces_of(store, user["id"])]}


async def _take_invite(store, code: str) -> tuple[dict, str]:
    digest = security.token_id(code)
    for ws in await store.list_records("workspace"):
        invite = next((i for i in ws.get("invites", []) if i["id"] == digest), None)
        if invite:
            if invite["expires_at"] < time.time():
                break
            ws["invites"] = [i for i in ws["invites"] if i["id"] != digest]  # single use
            return ws, invite["role"]
    raise HTTPException(400, "this invitation code is not valid or has expired")


@router.post("/api/auth/register", status_code=201)
async def register(body: Register, request: Request):
    store = request.app.state.store
    if os.environ.get("ALLOW_SIGNUP", "1") != "1" and not body.invite_code:
        raise HTTPException(403, "sign-up is by invitation only on this server")
    if await _user_by_email(store, body.email):
        raise HTTPException(409, "an account with this email already exists")
    now = time.time()
    user = {"id": f"usr_{secrets.token_hex(5)}", "email": body.email.lower(), "name": body.name,
            "password": security.hash_password(body.password), "created_at": now}
    if body.invite_code:
        ws, role = await _take_invite(store, body.invite_code)
    else:
        first = not await store.list_records("user")
        ws_id = DEFAULT_WS if first else f"ws_{secrets.token_hex(4)}"
        ws = await store.get_record("workspace", ws_id) or {"id": ws_id, "created_at": now, "members": [], "invites": []}
        ws["name"] = body.workspace_name or ws.get("name") or f"{body.name}'s workspace"
        role = "owner"
    ws["members"] = [*ws["members"], {"user_id": user["id"], "role": role, "joined_at": now}]
    await store.save_record("user", user)
    await store.save_record("workspace", ws)
    who = Principal(user["id"], user["name"], ws["id"], role)
    await audit(store, who, "account.created", f"user:{user['id']}", f"joined as {role}")
    return await _session_for(store, user)


@router.post("/api/auth/login")
async def login(body: Login, request: Request):
    store = request.app.state.store
    email = body.email.lower()
    recent = [t for t in _failures[email] if t > time.time() - 300]
    _failures[email] = recent
    if len(recent) >= 5:
        raise HTTPException(429, "too many failed attempts; wait five minutes")
    user = await _user_by_email(store, email)
    ok = await asyncio.to_thread(security.check_password, body.password, user["password"]) if user else False
    if not ok:
        _failures[email].append(time.time())
        raise HTTPException(401, "wrong email or password")
    _failures.pop(email, None)
    return await _session_for(store, user)


@router.post("/api/auth/logout", status_code=204)
async def logout(request: Request, authorization: str = Header("")):
    token = authorization.removeprefix("Bearer ").strip()
    if token:
        store = request.app.state.store
        session = await store.get_record("session", security.token_id(token))
        if session:
            await store.save_record("session", {**session, "expires_at": 0})


@router.get("/api/auth/me")
async def me(request: Request, who: Principal = Depends(principal)):
    store = request.app.state.store
    if who.kind == "service":
        return {"user": {"id": "service", "email": "", "name": who.name, "created_at": 0},
                "workspaces": [{"id": DEFAULT_WS, "name": "Default workspace", "role": "owner"}],
                "workspace_id": DEFAULT_WS, "role": "owner"}
    return {**await _me(store, await store.get_record("user", who.user_id)), "workspace_id": who.workspace_id,
            "role": who.role}


@router.patch("/api/auth/me")
async def edit_me(body: ProfileEdit, request: Request, who: Principal = Depends(principal)):
    store = request.app.state.store
    user = await store.get_record("user", who.user_id)
    if not user:
        raise HTTPException(400, "the service token has no profile")
    if body.new_password:
        if not await asyncio.to_thread(security.check_password, body.current_password, user["password"]):
            raise HTTPException(400, "your current password is wrong")
        user["password"] = security.hash_password(body.new_password)
    if body.name:
        user["name"] = body.name
    await store.save_record("user", user)
    await audit(store, who, "account.updated", f"user:{user['id']}",
                "password changed" if body.new_password else "profile edited")
    return await _me(store, user)


# --- workspaces ---

class WorkspaceIn(Strict):
    name: str = Field(min_length=1, max_length=80)


class InviteIn(Strict):
    role: Literal["viewer", "member", "owner"] = "member"


class MemberEdit(Strict):
    role: Literal["viewer", "member", "owner"]


async def _workspace(store, who: Principal) -> dict:
    ws = await store.get_record("workspace", who.workspace_id)
    if not ws:
        ws = {"id": who.workspace_id, "name": "Default workspace", "created_at": time.time(), "members": [],
              "invites": []}
        await store.save_record("workspace", ws)
    return ws


@router.post("/api/workspaces", status_code=201)
async def create_workspace(body: WorkspaceIn, request: Request, who: Principal = Depends(principal)):
    if who.kind == "service":
        raise HTTPException(400, "sign in as a person to create a workspace")
    store = request.app.state.store
    now = time.time()
    ws = {"id": f"ws_{secrets.token_hex(4)}", "name": body.name, "created_at": now,
          "members": [{"user_id": who.user_id, "role": "owner", "joined_at": now}], "invites": []}
    await store.save_record("workspace", ws)
    await audit(store, who, "workspace.created", f"workspace:{ws['id']}", body.name, ws["id"])
    return {"id": ws["id"], "name": ws["name"], "role": "owner"}


@router.get("/api/workspaces/current")
async def current_workspace(request: Request, who: Principal = Depends(principal)):
    store = request.app.state.store
    ws = await _workspace(store, who)
    users = {u["id"]: u for u in await store.list_records("user")}
    return {"id": ws["id"], "name": ws["name"], "role": who.role, "created_at": ws["created_at"],
            "members": [{"user_id": m["user_id"], "role": m["role"], "joined_at": m["joined_at"],
                         "name": users.get(m["user_id"], {}).get("name", "?"),
                         "email": users.get(m["user_id"], {}).get("email", "")} for m in ws["members"]],
            "invites": [{"role": i["role"], "expires_at": i["expires_at"], "created_by": i["created_by"]}
                        for i in ws.get("invites", []) if i["expires_at"] > time.time()]}


@router.patch("/api/workspaces/current")
async def rename_workspace(body: WorkspaceIn, request: Request, who: Principal = Depends(owner)):
    store = request.app.state.store
    ws = await _workspace(store, who)
    await store.save_record("workspace", {**ws, "name": body.name})
    await audit(store, who, "workspace.renamed", f"workspace:{ws['id']}", body.name)
    return {"id": ws["id"], "name": body.name}


@router.post("/api/workspaces/current/invites", status_code=201)
async def invite(body: InviteIn, request: Request, who: Principal = Depends(owner)):
    """The code is shown once; only its hash is stored. Valid for 7 days, single use."""
    store = request.app.state.store
    ws = await _workspace(store, who)
    code = f"inv_{secrets.token_urlsafe(18)}"
    expires = time.time() + 7 * 24 * 3600
    ws["invites"] = [*ws.get("invites", []), {"id": security.token_id(code), "role": body.role, "expires_at": expires,
                                              "created_by": who.name}]
    await store.save_record("workspace", ws)
    await audit(store, who, "member.invited", f"workspace:{ws['id']}", f"role {body.role}")
    return {"code": code, "role": body.role, "expires_at": expires}


@router.post("/api/workspaces/join")
async def join(request: Request, code: str = Query(max_length=100), who: Principal = Depends(principal)):
    if who.kind == "service":
        raise HTTPException(400, "sign in as a person to join a workspace")
    store = request.app.state.store
    ws, role = await _take_invite(store, code)
    if any(m["user_id"] == who.user_id for m in ws["members"]):
        raise HTTPException(409, "you are already a member")
    ws["members"].append({"user_id": who.user_id, "role": role, "joined_at": time.time()})
    await store.save_record("workspace", ws)
    await audit(store, who, "member.joined", f"workspace:{ws['id']}", f"role {role}", ws["id"])
    return {"id": ws["id"], "name": ws["name"], "role": role}


@router.patch("/api/workspaces/current/members/{user_id}")
async def change_member(user_id: str, body: MemberEdit, request: Request, who: Principal = Depends(owner)):
    store = request.app.state.store
    ws = await _workspace(store, who)
    member = next((m for m in ws["members"] if m["user_id"] == user_id), None)
    if not member:
        raise HTTPException(404, "member not found")
    if member["role"] == "owner" and body.role != "owner" and sum(m["role"] == "owner" for m in ws["members"]) == 1:
        raise HTTPException(400, "a workspace needs at least one owner")
    member["role"] = body.role
    await store.save_record("workspace", ws)
    await audit(store, who, "member.role_changed", f"user:{user_id}", body.role)
    return {"user_id": user_id, "role": body.role}


@router.delete("/api/workspaces/current/members/{user_id}", status_code=204)
async def remove_member(user_id: str, request: Request, who: Principal = Depends(owner)):
    store = request.app.state.store
    ws = await _workspace(store, who)
    rest = [m for m in ws["members"] if m["user_id"] != user_id]
    if len(rest) == len(ws["members"]):
        raise HTTPException(404, "member not found")
    if not any(m["role"] == "owner" for m in rest):
        raise HTTPException(400, "a workspace needs at least one owner")
    await store.save_record("workspace", {**ws, "members": rest})
    await audit(store, who, "member.removed", f"user:{user_id}")


@router.get("/api/audit")
async def audit_log(request: Request, who: Principal = Depends(principal), limit: int = Query(200, ge=1, le=500)):
    rows = [r for r in await request.app.state.store.list_records("audit") if r["workspace_id"] == who.workspace_id]
    return sorted(rows, key=lambda r: -r["created_at"])[:limit]
