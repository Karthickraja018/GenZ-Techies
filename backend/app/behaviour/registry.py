"""Digital Twin Registry: persistent identity, immutable versions, preset twins."""
import hashlib
import secrets
import time

from .. import config
from ..store import Store
from .models import TwinProfile

PRESET_NAMES = {
    "first_time": "Explorer (first-time visitor)",
    "low_vision": "Accessibility Seeker (low-vision user)",
    "impatient": "Quick Decider (impatient user)",
}
PRESET_EXTRAS = {  # what personas.json does not express
    "first_time": {"patience": 55, "literacy": "low", "reading": "medium", "needs": []},
    "low_vision": {"patience": 80, "literacy": "medium", "reading": "medium",
                   "needs": ["200% zoom", "keyboard-only navigation", "visible focus"]},
    "impatient": {"patience": 25, "literacy": "high", "reading": "high", "needs": []},
}


def preset_profiles() -> dict[str, TwinProfile]:
    out = {}
    for pid, p in config.personas().items():
        extra, behaviour = PRESET_EXTRAS[pid], p["behavior"]
        out[pid] = TwinProfile.model_validate({
            "name": PRESET_NAMES[pid],
            "description": p["name"],
            "experience_level": p["experience_level"],
            "goals": {"primary": p["goal_style"], "success_conditions": ["The journey's goal page is reached"]},
            "abilities": {"technical_literacy": extra["literacy"], "reading_ability": extra["reading"],
                          "accessibility_needs": extra["needs"],
                          "interaction": ["keyboard"] if p["browser"]["keyboard_only"] else ["mouse", "keyboard"]},
            "tendencies": {"exploration": behaviour["exploration"], "reading": behaviour["reading_tendency"],
                           "error_recovery": behaviour["error_recovery"], "patience": extra["patience"]},
            "browser": p["browser"], "limits": p["limits"],
            "preferences": p["preferences"], "constraints": p["constraints"],
        })
    return out


DEFAULT_WS = "default"


def preset_id(workspace_id: str, preset: str) -> str:
    """The default workspace keeps the original preset ids; other workspaces get their own copies."""
    return preset if workspace_id == DEFAULT_WS else f"{workspace_id}_{preset}"


def scoped_id(workspace_id: str, requested: str) -> str:
    """The id of a twin whose id the caller asked for. Ids are stored once for the whole server, so the request is
    combined with the workspace: another workspace asking for the same id gets a different twin, and cannot occupy
    (or find out about) ids used elsewhere, such as another workspace's preset twins."""
    return "twin_" + hashlib.sha256(f"{workspace_id}:{requested}".encode()).hexdigest()[:12]


def workspace_of(twin: dict) -> str:
    return twin.get("workspace_id") or DEFAULT_WS


async def create(store: Store, profile: TwinProfile, twin_id: str | None = None, source: str = "user",
                 workspace_id: str = DEFAULT_WS) -> dict | None:
    """Create a twin with version 1. Returns None if the id is taken."""
    twin_id = twin_id or f"twin_{secrets.token_hex(5)}"
    now = time.time()
    data = profile.model_dump()
    twin = {"id": twin_id, "source": source, "current_version": 1, "profile": data, "workspace_id": workspace_id,
            "active": True, "created_at": now, "updated_at": now}
    version = {"twin_id": twin_id, "version": 1, "profile": data, "change_reason": f"created ({source})",
               "observation_ids": [], "created_at": now}
    return twin if await store.create_twin(twin, version) else None


async def ensure_presets(store: Store, workspace_id: str = DEFAULT_WS) -> None:
    """Idempotent: existing preset twins, including evolved ones, are never overwritten."""
    existing = {t["id"] for t in await store.list_twins()}
    for preset, profile in preset_profiles().items():
        twin_id = preset_id(workspace_id, preset)
        if twin_id not in existing:
            await create(store, profile, twin_id, source="preset", workspace_id=workspace_id)


async def twins_of(store: Store, workspace_id: str) -> list[dict]:
    await ensure_presets(store, workspace_id)
    return [t for t in await store.list_twins() if workspace_of(t) == workspace_id]


async def add_version(store: Store, twin: dict, profile: TwinProfile, reason: str,
                      observation_ids: list[str]) -> int | None:
    """Append version current+1. Returns None if the twin changed since `twin` was read."""
    number = twin["current_version"] + 1
    row = {"twin_id": twin["id"], "version": number, "profile": profile.model_dump(), "change_reason": reason,
           "observation_ids": observation_ids, "created_at": time.time()}
    return number if await store.add_twin_version(twin["id"], twin["current_version"], row) else None
