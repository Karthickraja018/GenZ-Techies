"""AI provider setup per workspace: API keys added in the app, and which provider is tried first.

Secrets are encrypted at rest and never returned. The server's environment keys (GEMINI_API_KEY,
ANTHROPIC_API_KEY, ...) are used by the workspaces the operator allows (SERVER_KEY_WORKSPACES), when no key saved
in the app is free.
"""
import logging
import os
import time

from . import security
from .llm import ApiKey

log = logging.getLogger("llm")
KIND = "llm_key"
SETTINGS_KIND = "llm_settings"
PROVIDERS = {
    "gemini": {"name": "Google Gemini", "key_env": "GEMINI_API_KEY", "limit_scope": "Google Cloud project",
               "billing": "Has a free tier.",
               "key_url": "https://aistudio.google.com/apikey"},
    "groq": {"name": "Groq", "key_env": "GROQ_API_KEY", "limit_scope": "Groq organization",
             "billing": "Has a free tier.",
             "key_url": "https://console.groq.com/keys"},
    "openai": {"name": "OpenAI", "key_env": "OPENAI_API_KEY", "limit_scope": "OpenAI organization",
               "billing": "Billed per token.",
               "key_url": "https://platform.openai.com/api-keys"},
    "anthropic": {"name": "Anthropic", "key_env": "ANTHROPIC_API_KEY", "limit_scope": "Anthropic organization",
                  "billing": "Billed per token.",
                  "key_url": "https://platform.claude.com/settings/keys"},
    "openrouter": {"name": "OpenRouter", "key_env": "OPENROUTER_API_KEY", "limit_scope": "OpenRouter account",
                   "billing": "Billed per token, except its free model.",
                   "key_url": "https://openrouter.ai/settings/keys"},
}
REQUEST_KINDS = ("image", "text")  # requests with screenshots, and requests without


def server_keys_allowed(workspace_id: str) -> bool:
    """May this workspace spend the server's own provider keys? Only the operator decides, with SERVER_KEY_WORKSPACES:
    a comma-separated list of workspace ids, or * for every workspace. Unset: the default workspace only (the
    first account's, or the service token's). Anyone else brings their own keys."""
    allowed = {w.strip() for w in os.environ.get("SERVER_KEY_WORKSPACES", "default").split(",") if w.strip()}
    return "*" in allowed or workspace_id in allowed


async def records(store, workspace_id: str) -> list[dict]:
    """Oldest first."""
    return await store.list_records(KIND, workspace_id=workspace_id)


def unseal(record: dict) -> ApiKey | None:
    """None when the stored key cannot be read (SECRET_KEY missing or changed)."""
    try:
        return ApiKey(security.decrypt(record["secret_enc"]), record["label"])
    except ValueError:
        log.warning("stored API key %s cannot be decrypted", record["id"])
        return None


async def primary(store, workspace_id: str) -> dict[str, str]:
    """The workspace's primary provider per kind of request. A kind without one uses the configured order."""
    record = await store.get_record(SETTINGS_KIND, workspace_id)
    chosen = (record or {}).get("primary") or {}
    return {kind: chosen[kind] for kind in REQUEST_KINDS if chosen.get(kind) in PROVIDERS}


async def save_primary(store, workspace_id: str, chosen: dict[str, str | None]):
    existing = await store.get_record(SETTINGS_KIND, workspace_id)
    now = time.time()
    await store.save_record(SETTINGS_KIND, {
        "id": workspace_id, "workspace_id": workspace_id, "primary": {k: v for k, v in chosen.items() if v},
        "created_at": existing["created_at"] if existing else now, "updated_at": now})


async def gateway_for(store, gateway, workspace_id: str):
    """The gateway as this workspace sees it: its keys that are in use plus the server's, primary providers first."""
    if not hasattr(gateway, "with_keys"):  # test doubles
        return gateway
    keys: dict[str, list[ApiKey]] = {}
    for record in await records(store, workspace_id):
        if record["enabled"] and (key := unseal(record)):
            keys.setdefault(PROVIDERS[record["provider"]]["key_env"], []).append(key)
    return gateway.with_keys(keys, await primary(store, workspace_id), server=server_keys_allowed(workspace_id))
