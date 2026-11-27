"""Supabase store request shapes and retries, against a fake transport (not a real database)."""
import asyncio
import json
import re
from pathlib import Path

import httpx
import pytest

from app.store import LocalStore, StoreError, SupabaseStore, make_store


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


def test_version_append_is_an_rpc_and_never_retried():
    ok, seen = call(lambda r, n: httpx.Response(200, json=True), "add_twin_version", "t", 1, {"version": 2})
    assert ok is True and seen[0].url.path == "/rest/v1/rpc/add_twin_version"
    assert json.loads(seen[0].content) == {"p_twin_id": "t", "p_expected": 1, "p_version": {"version": 2}}
    attempts = []
    with pytest.raises(StoreError):
        call(lambda r, n: attempts.append(n) or httpx.Response(503), "create_twin", {}, {})
    assert attempts == [1]


def test_observations_never_overwrite_reviews():
    row = {"id": "o", "twin_id": "t", "run_id": "r", "observation_type": "retry", "validation_status": "pending",
           "created_at": 1.0}
    _, seen = call(lambda r, n: httpx.Response(201), "add_observations", [row])
    assert "ignore-duplicates" in seen[0].headers["prefer"] and seen[0].url.params["on_conflict"] == "id"
    _, seen = call(lambda r, n: httpx.Response(201), "add_observations", [])
    assert seen == []


def test_second_proposal_decision_is_refused():
    result, _ = call(lambda r, n: httpx.Response(200, json=[]), "add_proposal_decision",
                     {"id": "p", "twin_id": "t", "status": "approved"})
    assert result is False


def test_record_request_shapes():
    record = {"id": "prj_1", "name": "Acme", "created_at": 1.0}
    _, seen = call(lambda r, n: httpx.Response(201), "save_record", "project", record)
    assert seen[0].url.path == "/rest/v1/records" and seen[0].url.params["on_conflict"] == "kind,id"
    assert json.loads(seen[0].content) == {"kind": "project", "id": "prj_1", "data": record, "created_at": 1.0}
    found, seen = call(lambda r, n: httpx.Response(200, json=[{"data": record}]), "get_record", "project", "prj_1")
    assert found == record and seen[0].url.params["kind"] == "eq.project" and seen[0].url.params["id"] == "eq.prj_1"
    rows, _ = call(lambda r, n: httpx.Response(200, json=[]), "list_records", "project")
    assert rows == []


def test_local_records_are_upserted_and_listed_oldest_first(tmp_path):
    async def go():
        store = LocalStore(tmp_path)
        await store.save_record("project", {"id": "b", "created_at": 2.0, "n": 1})
        await store.save_record("project", {"id": "a", "created_at": 1.0, "n": 1})
        await store.save_record("project", {"id": "b", "created_at": 2.0, "n": 2})
        assert [(r["id"], r["n"]) for r in await store.list_records("project")] == [("a", 1), ("b", 2)]
        assert await store.get_record("project", "missing") is None and await store.list_records("other") == []
        assert await store.list_runs() == []  # records are not mistaken for runs

    asyncio.run(go())


def test_sign_in_records_are_cached_until_written():
    reads = []

    def transport(request):
        if request.method == "GET":
            reads.append(request.url.params["kind"])
            return httpx.Response(200, json=[{"data": {"id": "u", "members": []}}])
        return httpx.Response(201)

    async def go():
        store = SupabaseStore("https://x.supabase.co", "sb-key",
                              client=httpx.AsyncClient(transport=httpx.MockTransport(transport)))
        first = await store.get_record("workspace", "u")
        first["members"].append("changed by the caller")
        assert (await store.get_record("workspace", "u"))["members"] == [] and len(reads) == 1  # cached, own copy
        await store.save_record("workspace", {"id": "u", "created_at": 1.0})
        await store.get_record("workspace", "u")
        assert len(reads) == 2  # a write clears it at once
        await store.get_record("project", "u")
        await store.get_record("project", "u")
        assert len(reads) == 4  # other kinds are always read
        await store.close()

    asyncio.run(go())


def test_every_run_field_the_app_writes_is_a_column():
    """The local store accepts any field; Supabase rejects one that no migration created."""
    backend = Path(__file__).parent.parent
    sql = "".join(p.read_text(encoding="utf-8") for p in
                  [backend / "supabase" / "schema.sql", *sorted((backend / "supabase" / "migrations").glob("*.sql"))])
    table = re.search(r"create table if not exists runs \((.*?)\n\);", sql, re.S).group(1)
    columns = set(re.findall(r"^\s*(\w+)\s", table, re.M))
    columns |= set(re.findall(r"alter table runs add column if not exists (\w+)", sql))
    written = set()
    for source in (backend / "app").rglob("*.py"):
        for call in re.findall(r"\.update_run\(\w+(?:\[\"id\"\])?,((?:[^()]|\([^()]*\))*)\)", source.read_text(encoding="utf-8")):
            written |= set(re.findall(r"(\w+)=(?!=)", call))
    assert {"status", "cancel_requested"} <= written and written <= columns, written - columns
