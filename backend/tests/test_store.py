"""Supabase store request shapes and retries, against a fake transport (not a real database)."""
import asyncio
import json

import httpx
import pytest

from app.store import StoreError, SupabaseStore, make_store


def call(handler, method, *args, **kwargs):
    seen = []

    def transport(request):
        seen.append(request)
        return handler(request, len(seen))

    async def go():
        store = SupabaseStore("https://x.supabase.co/", "sb-key",
                              client=httpx.AsyncClient(transport=httpx.MockTransport(transport)), retry_delay=0)
        try:
            return await getattr(store, method)(*args, **kwargs)
        finally:
            await store.close()

    return asyncio.run(go()), seen


def test_upsert_step():
    _, seen = call(lambda r, n: httpx.Response(201), "add_step", "r1", "p1", {"step": 3})
    assert seen[0].url.params["on_conflict"] == "run_id,persona_id,step"
    assert "merge-duplicates" in seen[0].headers["prefer"] and seen[0].headers["apikey"] == "sb-key"
    assert json.loads(seen[0].content)["step"] == 3


def test_retries_server_errors_but_not_client_errors():
    _, seen = call(lambda r, n: httpx.Response(503 if n < 3 else 201), "save_report", "r1", {})
    assert len(seen) == 3
    with pytest.raises(StoreError):
        call(lambda r, n: httpx.Response(400, text="bad"), "save_report", "r1", {})


def test_claim_is_never_retried():
    attempts = []

    def handler(r, n):
        attempts.append(n)
        return httpx.Response(503)

    with pytest.raises(StoreError):
        call(handler, "claim_run", "w1")
    assert attempts == [1]


def test_persona_runs_join_their_steps():
    def handler(r, n):
        if r.url.path.endswith("persona_runs"):
            return httpx.Response(200, json=[{"persona_id": "a", "data": {"persona": "a"}}])
        return httpx.Response(200, json=[{"persona_id": "a", "data": {"step": 1}}, {"persona_id": "b", "data": {}}])

    result, _ = call(handler, "get_persona_runs", "r1")
    assert result == [{"persona": "a", "events": [{"step": 1}]}]


def test_missing_screenshot_is_none():
    result, _ = call(lambda r, n: httpx.Response(400), "get_screenshot", "r", "p", "s.jpg")
    assert result is None


@pytest.mark.parametrize("url,key,hint", [
    ("postgresql://postgres:pw@db.x.supabase.co:5432/postgres", "sb_secret_x", "project URL"),
    ("https://x.supabase.co", "sb_publishable_x", "secret key"),
])
def test_wrong_settings_are_explained(monkeypatch, url, key, hint):
    monkeypatch.setenv("SUPABASE_URL", url)
    monkeypatch.setenv("SUPABASE_KEY", key)
    with pytest.raises(RuntimeError, match=hint):
        make_store()
