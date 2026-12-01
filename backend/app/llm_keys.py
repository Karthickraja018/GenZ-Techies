"""API keys added in the app, per workspace. Secrets are encrypted at rest and never returned.

The server's environment keys (GEMINI_API_KEY, GROQ_API_KEY) keep working and are tried after these.
"""
import logging

from . import security
from .llm import ApiKey

log = logging.getLogger("llm")
KIND = "llm_key"
PROVIDERS = {
    "gemini": {"name": "Google Gemini", "key_env": "GEMINI_API_KEY", "limit_scope": "Google Cloud project",
               "key_url": "https://aistudio.google.com/apikey"},
    "groq": {"name": "Groq", "key_env": "GROQ_API_KEY", "limit_scope": "Groq organization",
             "key_url": "https://console.groq.com/keys"},
}


async def records(store, workspace_id: str) -> list[dict]:
    """Oldest first, which is the rotation order."""
    return [r for r in await store.list_records(KIND) if r["workspace_id"] == workspace_id]


def unseal(record: dict) -> ApiKey | None:
    """None when the stored key cannot be read (SECRET_KEY missing or changed)."""
    try:
        return ApiKey(security.decrypt(record["secret_enc"]), record["label"])
    except ValueError:
        log.warning("stored API key %s cannot be decrypted", record["id"])
        return None


async def gateway_for(store, gateway, workspace_id: str):
    """The gateway as this workspace sees it: its keys that are in use, plus the server's."""
    if not hasattr(gateway, "with_keys"):  # test doubles
        return gateway
    keys: dict[str, list[ApiKey]] = {}
    for record in await records(store, workspace_id):
        if record["enabled"] and (key := unseal(record)):
            keys.setdefault(PROVIDERS[record["provider"]]["key_env"], []).append(key)
    return gateway.with_keys(keys)
