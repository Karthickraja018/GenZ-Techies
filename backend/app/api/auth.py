"""Accounts, sessions, workspaces, invitations and the audit log.

Every data endpoint depends on `principal`: a signed-in user acting in one workspace (header
`X-Workspace`, default: their first). The optional RUN_TOKEN (header `X-Run-Token`) remains as a
service credential for scripts and acts as owner of the default workspace.

Roles: owner (settings, members, integrations), member (everything else), viewer (read only).
"""
import asyncio
import copy
import hashlib
import hmac
import os
import re
import secrets
import time
from dataclasses import dataclass
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from .. import maintenance, security, throttle

router = APIRouter()
DEFAULT_WS = "default"
ROLES = ("viewer", "member", "owner")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
# Failed sign-ins: per address and e-mail together (so a stranger cannot lock someone out from everywhere), per
# address, and a high ceiling per e-mail against guessing spread over many addresses.
LOGIN_LIMITS = (("login-pair", 5, 300), ("login-ip", 30, 300), ("login-email", 60, 3600))
SIGNUP_PER_HOUR = 10
_dummy: list[str] = []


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


@dataclass
class Account:
    """A signed-in person (or the service token), before any workspace is chosen. May have no workspace."""
    kind: str
    user: dict | None
    token_id: str | None
    memberships: list[tuple[dict, str]]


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
    for ws in await store.list_records("workspace", contains={"members": [{"user_id": user_id}]}):
        out.append((ws, next(m["role"] for m in ws["members"] if m["user_id"] == user_id)))
    return out


async def update_workspace(store, workspace_id: str, change) -> dict:
    """Read, `change(copy)` and save a workspace without losing a concurrent edit: the save fails if someone else
    saved first, and then the change is applied again to the new copy. `change` may raise HTTPException."""
    for _ in range(8):
        current = await store.get_record("workspace", workspace_id)
        if not current:
            raise HTTPException(404, "workspace not found")
        updated = change(copy.deepcopy(current))
        if await store.replace_record("workspace", updated, current.get("rev", 0)):
            return {**updated, "rev": current.get("rev", 0) + 1}
        await asyncio.sleep(0.05)
    raise HTTPException(409, "the workspace was being changed by someone else; try again")


async def _account(request: Request, authorization: str, x_run_token: str) -> Account:
    store = request.app.state.store
    expected = os.environ.get("RUN_TOKEN")
    if expected and x_run_token and secrets.compare_digest(x_run_token.encode(), expected.encode()):
        return Account("service", None, None, [])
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
    return Account("user", user, session["id"], memberships)


async def account(request: Request, authorization: str = Header(""), x_run_token: str = Header("")) -> Account:
    """Who is signed in, whether or not they belong to a workspace (for 'me', creating or joining a workspace)."""
    return await _account(request, authorization, x_run_token)


def choose_workspace(acct: Account, wanted: str) -> tuple[dict, str] | None:
    """The workspace a request acts in: the one named by X-Workspace, else the person's first."""
    chosen = next(((ws, role) for ws, role in acct.memberships if ws["id"] == wanted), None) if wanted else None
    if wanted and not chosen:
        raise HTTPException(403, "you are not a member of that workspace")
    return chosen or (acct.memberships[0] if acct.memberships else None)


async def principal(request: Request, authorization: str = Header(""), x_run_token: str = Header(""),
                    x_workspace: str = Header("")) -> Principal:
    acct = await _account(request, authorization, x_run_token)
    if acct.kind == "service":
        return Principal("service", "service token", DEFAULT_WS, "owner", "service")
    picked = choose_workspace(acct, x_workspace)
    if not picked:
        raise HTTPException(403, "you are not a member of any workspace")
    ws, role = picked
    return Principal(acct.user["id"], acct.user["name"], ws["id"], role)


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


class DeleteAccount(Strict):
    current_password: str = Field(max_length=200)


class JoinIn(Strict):
    code: str = Field(min_length=1, max_length=100)  # in the body, so it never appears in an access log


def _email_key(email: str) -> str:
    return "em_" + hashlib.sha256(email.lower().encode()).hexdigest()[:40]


async def _user_by_email(store, email: str) -> dict | None:
    """Through the e-mail index; accounts from before the index existed are found by a filtered search and indexed."""
    email = email.lower()
    entry = await store.get_record("email", _email_key(email))
    if entry:
        return await store.get_record("user", entry["user_id"])
    found = await store.list_records("user", contains={"email": email})
    if found:
        await store.create_record("email", {"id": _email_key(email), "user_id": found[0]["id"],
                                            "created_at": found[0]["created_at"]})
    return found[0] if found else None


async def _any_user(store) -> bool:
    return bool(await store.list_records("user", latest=1))


async def signup_open(store) -> bool:
    """ALLOW_SIGNUP=1 opens sign-up to anyone, 0 closes it. Unset: open only until the first account exists, so a
    fresh server can be claimed by its owner but never becomes a free service by accident."""
    setting = os.environ.get("ALLOW_SIGNUP", "")
    return setting == "1" if setting else not await _any_user(store)


async def _dummy_hash() -> str:
    """Checked against when the e-mail is unknown, so a missing account takes as long to refuse as a wrong password."""
    if not _dummy:
        _dummy.append(await asyncio.to_thread(security.hash_password, secrets.token_hex(8)))
    return _dummy[0]


async def _session_for(store, user: dict) -> dict:
    token = security.new_token()
    now = time.time()
    await store.save_record("session", {"id": security.token_id(token), "user_id": user["id"], "created_at": now,
                                        "expires_at": now + security.SESSION_TTL_S})
    return {"token": token, "expires_at": now + security.SESSION_TTL_S, **await _me(store, user)}


async def revoke_sessions(store, user_id: str, keep: str | None = None):
    """End every session of a person, except the one that is asking (`keep`)."""
    for session in await store.list_records("session", contains={"user_id": user_id}):
        if session["id"] != keep:
            await store.delete_record("session", session["id"])


async def _me(store, user: dict, memberships: list | None = None) -> dict:
    memberships = await _workspaces_of(store, user["id"]) if memberships is None else memberships
    return {"user": {k: user[k] for k in ("id", "email", "name", "created_at")},
            "workspaces": [{"id": ws["id"], "name": ws["name"], "role": role} for ws, role in memberships]}


async def _take_invite(store, code: str) -> tuple[dict, str, str]:
    """Use up an invitation: (workspace, role, claim id). The claim is a record that can exist only once, so two
    people cannot use the same code at the same moment."""
    digest = security.token_id(code)
    for ws in await store.list_records("workspace", contains={"invites": [{"id": digest}]}):
        invite = next((i for i in ws.get("invites", []) if i["id"] == digest), None)
        if invite and invite["expires_at"] >= time.time() and await store.create_record(
                "invite_used", {"id": digest, "created_at": time.time(), "expires_at": invite["expires_at"]}):
            return ws, invite["role"], digest
    raise HTTPException(400, "this invitation code is not valid or has expired")


def _join(workspace: dict, user_id: str, role: str, digest: str | None = None) -> dict:
    """The workspace with one more member and the used invitation removed."""
    if any(m["user_id"] == user_id for m in workspace["members"]):
        raise HTTPException(409, "you are already a member")
    workspace["members"] = [*workspace["members"], {"user_id": user_id, "role": role, "joined_at": time.time()}]
    workspace["invites"] = [i for i in workspace.get("invites", []) if i["id"] != digest]
    return workspace


async def _join_with_invite(store, user_id: str, ws: dict, role: str, claim: str) -> dict:
    try:
        return await update_workspace(store, ws["id"], lambda w: _join(w, user_id, role, claim))
    except HTTPException:
        await store.delete_record("invite_used", claim)  # the invitation was not used after all
        raise


async def _new_workspace(store, user: dict, body: Register, first: bool, now: float) -> dict:
    ws_id = DEFAULT_WS if first else f"ws_{secrets.token_hex(4)}"
    fresh = {"id": ws_id, "created_at": now, "name": body.workspace_name or f"{body.name}'s workspace",
             "members": [{"user_id": user["id"], "role": "owner", "joined_at": now}], "invites": []}
    if await store.create_record("workspace", fresh):
        return fresh
    # the default workspace exists already (the service token creates it): the first account takes it over
    return await update_workspace(store, ws_id, lambda w: _join(w, user["id"], "owner"))


@router.post("/api/auth/register", status_code=201)
async def register(body: Register, request: Request):
    store = request.app.state.store
    ip = throttle.client_ip(request)
    await throttle.check(store, "signup", ip, SIGNUP_PER_HOUR, 3600)
    first = not await _any_user(store)
    setup_code, invite_code = os.environ.get("BOOTSTRAP_CODE", ""), body.invite_code
    if first and setup_code:  # a new server is claimed with the code only its operator knows
        if not hmac.compare_digest(invite_code.encode(), setup_code.encode()):
            raise HTTPException(403, "this server is not set up yet: enter the setup code in the invitation field")
        invite_code = ""
    elif not invite_code and not await signup_open(store):
        raise HTTPException(403, "sign-up is by invitation only on this server")
    await throttle.hit(store, "signup", ip, 3600)
    email = body.email.lower()
    if await _user_by_email(store, email):
        raise HTTPException(409, "an account with this email already exists")
    now = time.time()
    user = {"id": f"usr_{secrets.token_hex(5)}", "email": email, "name": body.name,
            "password": await asyncio.to_thread(security.hash_password, body.password), "created_at": now}
    invited = await _take_invite(store, invite_code) if invite_code else None
    # the e-mail index can hold each address once, even for two sign-ups at the same moment
    if not await store.create_record("email", {"id": _email_key(email), "user_id": user["id"], "created_at": now}):
        if invited:
            await store.delete_record("invite_used", invited[2])
        raise HTTPException(409, "an account with this email already exists")
    await store.save_record("user", user)
    if invited:
        ws, role, claim = invited
        ws = await _join_with_invite(store, user["id"], ws, role, claim)
    else:
        ws, role = await _new_workspace(store, user, body, first, now), "owner"
    who = Principal(user["id"], user["name"], ws["id"], role)
    await audit(store, who, "account.created", f"user:{user['id']}", f"joined as {role}")
    return await _session_for(store, user)


@router.post("/api/auth/login")
async def login(body: Login, request: Request):
    store = request.app.state.store
    email, ip = body.email.lower(), throttle.client_ip(request)
    keys = {"login-pair": f"{email}|{ip}", "login-ip": ip, "login-email": email}
    for scope, limit, window in LOGIN_LIMITS:
        await throttle.check(store, scope, keys[scope], limit, window)
    user = await _user_by_email(store, email)
    right = await asyncio.to_thread(security.check_password, body.password, user["password"] if user else await _dummy_hash())
    if not (user and right):
        for scope, _, window in LOGIN_LIMITS:
            await throttle.hit(store, scope, keys[scope], window)
        raise HTTPException(401, "wrong email or password")
    await throttle.clear(store, "login-pair", keys["login-pair"])
    return await _session_for(store, user)


@router.post("/api/auth/logout", status_code=204)
async def logout(request: Request, authorization: str = Header("")):
    token = authorization.removeprefix("Bearer ").strip()
    if token:
        await request.app.state.store.delete_record("session", security.token_id(token))


@router.get("/api/auth/me")
async def me(request: Request, acct: Account = Depends(account), x_workspace: str = Header("")):
    """Works without a workspace (`workspace_id` and `role` are then null), so a person who was removed from
    their only workspace can still sign in and then create or join another."""
    if acct.kind == "service":
        return {"user": {"id": "service", "email": "", "name": "service token", "created_at": 0},
                "workspaces": [{"id": DEFAULT_WS, "name": "Default workspace", "role": "owner"}],
                "workspace_id": DEFAULT_WS, "role": "owner"}
    chosen = next(((ws, role) for ws, role in acct.memberships if ws["id"] == x_workspace), None)  # a stale header
    picked = chosen or (acct.memberships[0] if acct.memberships else None)  # is ignored, not an error
    return {**await _me(request.app.state.store, acct.user, acct.memberships),
            "workspace_id": picked[0]["id"] if picked else None, "role": picked[1] if picked else None}


@router.patch("/api/auth/me")
async def edit_me(body: ProfileEdit, request: Request, acct: Account = Depends(account)):
    store = request.app.state.store
    user = acct.user
    if not user:
        raise HTTPException(400, "the service token has no profile")
    if body.new_password:
        if not await asyncio.to_thread(security.check_password, body.current_password, user["password"]):
            raise HTTPException(400, "your current password is wrong")
        user["password"] = await asyncio.to_thread(security.hash_password, body.new_password)
    if body.name:
        user["name"] = body.name
    await store.save_record("user", user)
    if body.new_password:  # anyone who had this account's old password or a stolen token is signed out
        await revoke_sessions(store, user["id"], keep=acct.token_id)
    picked = acct.memberships[0] if acct.memberships else None
    who = Principal(user["id"], user["name"], picked[0]["id"] if picked else DEFAULT_WS, picked[1] if picked else "viewer")
    await audit(store, who, "account.updated", f"user:{user['id']}",
                "password changed, other sessions ended" if body.new_password else "profile edited")
    return await _me(store, user, acct.memberships)


@router.delete("/api/auth/me", status_code=204)
async def delete_me(body: DeleteAccount, request: Request, acct: Account = Depends(account)):
    """Delete the signed-in account. A workspace where this person is the only member is deleted with everything in
    it; in any other they are removed (and cannot leave it without an owner)."""
    store, user = request.app.state.store, acct.user
    if not user:
        raise HTTPException(400, "the service token has no account")
    if not await asyncio.to_thread(security.check_password, body.current_password, user["password"]):
        raise HTTPException(400, "your current password is wrong")
    for ws, _ in acct.memberships:
        others = [m for m in ws["members"] if m["user_id"] != user["id"]]
        if others and not any(m["role"] == "owner" for m in others):
            raise HTTPException(409, f"'{ws['name']}' would be left without an owner: make someone else an owner first")
    for ws, role in acct.memberships:
        if any(m["user_id"] != user["id"] for m in ws["members"]):
            await update_workspace(store, ws["id"], lambda w: {**w, "members": [m for m in w["members"]
                                                                                  if m["user_id"] != user["id"]]})
            await audit(store, Principal(user["id"], user["name"], ws["id"], role), "account.deleted",
                        f"user:{user['id']}", "left the workspace", ws["id"])
        else:
            await maintenance.purge_workspace(store, ws["id"])
    await revoke_sessions(store, user["id"])
    await store.delete_record("email", _email_key(user["email"]))
    await store.delete_record("user", user["id"])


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
        await store.create_record("workspace", {"id": who.workspace_id, "name": "Default workspace",
                                                "created_at": time.time(), "members": [], "invites": []})
        ws = await store.get_record("workspace", who.workspace_id)
    return ws


@router.post("/api/workspaces", status_code=201)
async def create_workspace(body: WorkspaceIn, request: Request, acct: Account = Depends(account)):
    if acct.kind == "service":
        raise HTTPException(400, "sign in as a person to create a workspace")
    store = request.app.state.store
    now = time.time()
    ws = {"id": f"ws_{secrets.token_hex(4)}", "name": body.name, "created_at": now,
          "members": [{"user_id": acct.user["id"], "role": "owner", "joined_at": now}], "invites": []}
    await store.create_record("workspace", ws)
    await audit(store, Principal(acct.user["id"], acct.user["name"], ws["id"], "owner"), "workspace.created",
                f"workspace:{ws['id']}", body.name, ws["id"])
    return {"id": ws["id"], "name": ws["name"], "role": "owner"}


@router.get("/api/workspaces/current")
async def current_workspace(request: Request, who: Principal = Depends(principal)):
    store = request.app.state.store
    ws = await _workspace(store, who)
    people = await asyncio.gather(*(store.get_record("user", m["user_id"]) for m in ws["members"]))
    users = {u["id"]: u for u in people if u}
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
    await update_workspace(store, ws["id"], lambda w: {**w, "name": body.name})
    await audit(store, who, "workspace.renamed", f"workspace:{ws['id']}", body.name)
    return {"id": ws["id"], "name": body.name}


@router.delete("/api/workspaces/current", status_code=204)
async def delete_workspace(request: Request, confirm: str = Query(max_length=80), who: Principal = Depends(owner)):
    """Delete the workspace and everything in it for good: runs, evidence, projects, knowledge, stored keys, twins.
    `confirm` must be the workspace's name."""
    store = request.app.state.store
    ws = await _workspace(store, who)
    if confirm != ws["name"]:
        raise HTTPException(400, "type the workspace's name to confirm that everything in it is deleted")
    if await store.list_runs(1, workspace_id=ws["id"], status="running"):
        raise HTTPException(409, "a run is in progress; cancel it first")
    removed = await maintenance.purge_workspace(store, ws["id"])
    await audit(store, who, "workspace.deleted", f"workspace:{ws['id']}", ", ".join(f"{n} {k}" for k, n in removed.items()),
                "system-log")


@router.post("/api/workspaces/current/invites", status_code=201)
async def invite(body: InviteIn, request: Request, who: Principal = Depends(owner)):
    """The code is shown once; only its hash is stored. Valid for 7 days, single use."""
    store = request.app.state.store
    ws = await _workspace(store, who)
    code = f"inv_{secrets.token_urlsafe(18)}"
    expires = time.time() + 7 * 24 * 3600
    entry = {"id": security.token_id(code), "role": body.role, "expires_at": expires, "created_by": who.name}
    await update_workspace(store, ws["id"], lambda w: {**w, "invites": [*w.get("invites", []), entry]})
    await audit(store, who, "member.invited", f"workspace:{ws['id']}", f"role {body.role}")
    return {"code": code, "role": body.role, "expires_at": expires}


@router.post("/api/workspaces/join")
async def join(body: JoinIn, request: Request, acct: Account = Depends(account)):
    if acct.kind == "service":
        raise HTTPException(400, "sign in as a person to join a workspace")
    store = request.app.state.store
    ws, role, claim = await _take_invite(store, body.code)
    ws = await _join_with_invite(store, acct.user["id"], ws, role, claim)
    await audit(store, Principal(acct.user["id"], acct.user["name"], ws["id"], role), "member.joined",
                f"workspace:{ws['id']}", f"role {role}", ws["id"])
    return {"id": ws["id"], "name": ws["name"], "role": role}


@router.patch("/api/workspaces/current/members/{user_id}")
async def change_member(user_id: str, body: MemberEdit, request: Request, who: Principal = Depends(owner)):
    store = request.app.state.store

    def change(ws: dict) -> dict:
        member = next((m for m in ws["members"] if m["user_id"] == user_id), None)
        if not member:
            raise HTTPException(404, "member not found")
        if member["role"] == "owner" and body.role != "owner" and sum(m["role"] == "owner" for m in ws["members"]) == 1:
            raise HTTPException(400, "a workspace needs at least one owner")
        member["role"] = body.role
        return ws

    await update_workspace(store, who.workspace_id, change)
    await audit(store, who, "member.role_changed", f"user:{user_id}", body.role)
    return {"user_id": user_id, "role": body.role}


@router.delete("/api/workspaces/current/members/{user_id}", status_code=204)
async def remove_member(user_id: str, request: Request, who: Principal = Depends(owner)):
    store = request.app.state.store

    def remove(ws: dict) -> dict:
        rest = [m for m in ws["members"] if m["user_id"] != user_id]
        if len(rest) == len(ws["members"]):
            raise HTTPException(404, "member not found")
        if not any(m["role"] == "owner" for m in rest):
            raise HTTPException(400, "a workspace needs at least one owner")
        return {**ws, "members": rest}

    await update_workspace(store, who.workspace_id, remove)
    await audit(store, who, "member.removed", f"user:{user_id}")


@router.get("/api/audit")
async def audit_log(request: Request, who: Principal = Depends(principal), limit: int = Query(200, ge=1, le=500)):
    rows = await request.app.state.store.list_records("audit", workspace_id=who.workspace_id, latest=limit)
    return sorted(rows, key=lambda r: -r["created_at"])
