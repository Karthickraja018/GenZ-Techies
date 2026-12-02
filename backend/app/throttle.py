"""Attempt counters for sign-in and sign-up, kept in the store.

Unlike a counter in memory they survive a restart and are shared by every server that uses the same database.
Keys are hashed, so no e-mail address or IP address is stored in the clear. Rows expire and are removed by
`maintenance.sweep`.
"""
import hashlib
import os
import time

from fastapi import HTTPException, Request

KIND = "throttle"
MAX_HITS = 100


def client_ip(request: Request) -> str:
    """The caller's address. Behind a trusted proxy (TRUST_PROXY=1, e.g. Render) the last X-Forwarded-For entry
    is the one the proxy added; otherwise the header could be forged by the caller, so it is ignored."""
    if os.environ.get("TRUST_PROXY") == "1":
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[-1].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


def _id(scope: str, key: str) -> str:
    return f"{scope}:{hashlib.sha256(key.encode()).hexdigest()[:32]}"


async def check(store, scope: str, key: str, limit: int, window: int) -> None:
    """Raise 429 (with Retry-After) when `key` already has `limit` recorded attempts in the last `window` seconds."""
    row = await store.get_record(KIND, _id(scope, key))
    now = time.time()
    hits = [t for t in (row or {}).get("hits", []) if t > now - window]
    if len(hits) >= limit:
        retry = max(1, int(hits[0] + window - now) + 1)
        raise HTTPException(429, f"too many attempts; try again in {retry // 60 + 1} minute(s)",
                            headers={"Retry-After": str(retry)})


async def hit(store, scope: str, key: str, window: int) -> None:
    """Record one attempt."""
    row = await store.get_record(KIND, _id(scope, key))
    now = time.time()
    hits = [t for t in (row or {}).get("hits", []) if t > now - window][-MAX_HITS:]
    await store.save_record(KIND, {"id": _id(scope, key), "created_at": (row or {}).get("created_at", now),
                                   "hits": [*hits, now], "expires_at": now + window})


async def clear(store, scope: str, key: str) -> None:
    await store.delete_record(KIND, _id(scope, key))
