"""API keys saved per workspace: storage, permissions, isolation and the key check (no network needed)."""
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import llm_keys

SECRET = "gsk_workspace_secret_1234"


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name, value in {"RUNS_DIR": str(tmp_path), "RUN_TOKEN": "", "SUPABASE_URL": "", "SUPABASE_KEY": "",
                        "WORKER_ENABLED": "0", "SECRET_KEY": "test-secret", "GEMINI_API_KEY": "",
                        "GROQ_API_KEY": "", "ALLOW_SIGNUP": "1"}.items():
        monkeypatch.setenv(name, value)
    from app.main import app
    with TestClient(app) as c:
        yield c


def signup(client, email, **extra) -> dict:
    r = client.post("/api/auth/register", json={"email": email, "password": "correct horse", "name": "Tester", **extra})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def add(client, headers, **body):
    return client.post("/api/llm/keys", json={"provider": "groq", "api_key": SECRET, **body}, headers=headers)


def groq(setup: dict) -> dict:
    return next(p for p in setup["providers"] if p["id"] == "groq")


def ready(client, headers) -> set[str]:
    return {m["model"] for m in client.get("/api/llm", headers=headers).json()["models"] if m["ready"]}


def test_supported_models_are_listed_before_any_key_exists(client):
    setup = client.get("/api/llm", headers=signup(client, "a@example.com")).json()
    vision = {m["model"] for m in setup["models"] if m["vision"]}
    assert {"gemini-3.5-flash-lite", "qwen/qwen3.8-27b"} <= vision and not any(m["ready"] for m in setup["models"])
    assert [p["id"] for p in setup["providers"]] == ["gemini", "groq", "openai", "anthropic", "openrouter"]
    assert all(p["keys"] == [] and p["vision"] for p in setup["providers"])
    assert {"gpt-6.2-sol", "claude-opus-5-5", "google/gemini-3.8-flash"} <= vision
    assert client.get("/api/llm").status_code == 401


def test_key_is_stored_encrypted_and_never_returned(client, tmp_path):
    alice = signup(client, "a@example.com")
    created = add(client, alice)
    assert created.status_code == 201 and created.json()["label"] == "Key 1"
    listed = client.get("/api/llm", headers=alice)
    assert SECRET not in created.text + listed.text and groq(listed.json())["keys"][0]["hint"].endswith("1234")
    assert "qwen/qwen3.8-27b" in ready(client, alice)
    assert all(SECRET not in f.read_text(encoding="utf-8") for f in tmp_path.rglob("*.json"))
    assert add(client, alice).status_code == 409  # the same key twice
    assert add(client, alice, api_key="has a space in it").status_code == 422
    assert add(client, alice, provider="other").status_code == 422


def test_pause_and_remove(client, tmp_path):
    alice = signup(client, "a@example.com")
    key_id = add(client, alice, label="Team").json()["id"]
    assert client.patch(f"/api/llm/keys/{key_id}", json={"enabled": False}, headers=alice).status_code == 200
    assert ready(client, alice) == set()
    start = client.post("/api/runs", json={}, headers=alice)
    assert start.status_code == 400 and "no LLM API key" in start.json()["detail"]
    assert client.delete(f"/api/llm/keys/{key_id}", headers=alice).status_code == 204
    assert groq(client.get("/api/llm", headers=alice).json())["keys"] == []
    assert key_id not in (tmp_path / "_records" / "llm_key.json").read_text(encoding="utf-8")


def test_only_owners_change_keys_and_workspaces_are_isolated(client, monkeypatch):
    alice = signup(client, "a@example.com")
    key_id = add(client, alice).json()["id"]
    bob = signup(client, "b@example.com")  # owner of a separate workspace
    assert groq(client.get("/api/llm", headers=bob).json())["keys"] == [] and ready(client, bob) == set()
    assert client.delete(f"/api/llm/keys/{key_id}", headers=bob).status_code == 404

    code = client.post("/api/workspaces/current/invites", json={"role": "member"}, headers=alice).json()["code"]
    carol = signup(client, "c@example.com", invite_code=code)
    assert add(client, carol, api_key="gsk_another_key_5678").status_code == 403
    assert client.delete(f"/api/llm/keys/{key_id}", headers=carol).status_code == 403
    assert "qwen/qwen3.8-27b" in ready(client, carol)  # members use the workspace's keys

    monkeypatch.setenv("GEMINI_API_KEY", "server-gemini-secret")
    monkeypatch.setenv("SERVER_KEY_WORKSPACES", "*")  # by default only the operator's own workspace may use it
    shown = client.get("/api/llm", headers=bob)
    server = shown.json()["providers"][0]["keys"]
    assert server[0]["source"] == "server" and server[0]["hint"] is None
    assert "server-gemini-secret" not in shown.text and "cret" not in json.dumps(server)  # not even the last characters


def test_gateway_uses_workspace_keys_in_order(client):
    alice = signup(client, "a@example.com")
    add(client, alice, label="one")
    add(client, alice, label="two", api_key="gsk_second_secret_5678")
    state = client.app.state

    gateway = asyncio.run(llm_keys.gateway_for(state.store, state.gateway, "default"))
    assert [k.label for k in gateway.keys_for(gateway.lanes["groq_qwen"])] == ["one", "two"]
    assert not state.gateway.available("decide")


def test_saving_needs_a_secret_key_and_a_changed_one_is_reported(client, monkeypatch):
    alice = signup(client, "a@example.com")
    add(client, alice)
    monkeypatch.setenv("SECRET_KEY", "rotated")
    setup = client.get("/api/llm", headers=alice).json()
    assert groq(setup)["keys"][0]["readable"] is False and ready(client, alice) == set()
    monkeypatch.delenv("SECRET_KEY")
    assert client.get("/api/llm", headers=alice).json()["can_store"] is False
    refused = add(client, alice, api_key="gsk_another_key_5678")
    assert refused.status_code == 400 and "SECRET_KEY" in refused.json()["detail"]


def test_check_reports_which_models_the_key_can_use(client):
    alice = signup(client, "a@example.com")
    key_id = add(client, alice).json()["id"]
    replies = [httpx.Response(200, json={"data": [{"id": "qwen/qwen3.8-27b"}]}),
               httpx.Response(401, text=f"Invalid API Key {SECRET}")]
    seen = []

    def transport(request):
        seen.append(request)
        return replies[len(seen) - 1]

    client.app.state.gateway.client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
    good = client.post(f"/api/llm/keys/{key_id}/check", headers=alice).json()
    assert good["ok"] and good["available"] == ["qwen/qwen3.8-27b"] and "openai/gpt-oss-20b" in good["missing"]
    assert seen[0].method == "GET" and seen[0].url.path == "/openai/v1/models"
    bad = client.post(f"/api/llm/keys/{key_id}/check", headers=alice)
    assert not bad.json()["ok"] and "rejected" in bad.json()["message"] and SECRET not in bad.text
    after = client.get("/api/llm", headers=alice)
    assert groq(after.json())["keys"][0]["state"]["invalid"] and SECRET not in after.text


# --- the primary provider ---

def routing(client, headers, **body):
    return client.put("/api/llm/routing", json=body, headers=headers)


def test_the_primary_provider_is_saved_per_workspace_and_orders_the_routes(client):
    alice = signup(client, "a@example.com")
    before = client.get("/api/llm", headers=alice).json()
    assert before["routing"] == {"image": None, "text": None}
    defaults = {kind: orders["default"] for kind, orders in before["routes"].items()}
    assert defaults["image"][0] == "gemini_lite" and defaults["text"][0] == "groq_gpt_oss_120b"
    assert before["routes"]["image"]["openrouter"][0] == "openrouter_gemini"  # a preview of each choice

    saved = routing(client, alice, image="anthropic", text="openai")
    assert saved.status_code == 200 and saved.json() == {"image": "anthropic", "text": "openai"}
    after = client.get("/api/llm", headers=alice).json()
    assert after["routes"]["image"]["anthropic"][:3] == ["anthropic_opus", "anthropic_sonnet", "anthropic_haiku"]
    assert after["routes"]["image"]["default"] == defaults["image"]  # "default" stays the configured order
    assert after["routes"]["text"]["openai"][:2] == ["openai_sol", "openai_luna"] and after["routing"] == saved.json()
    add(client, alice)
    state = client.app.state
    gateway = asyncio.run(llm_keys.gateway_for(state.store, state.gateway, "default"))
    assert gateway.primary == {"image": "anthropic", "text": "openai"}

    bob = signup(client, "b@example.com")
    assert client.get("/api/llm", headers=bob).json()["routing"] == {"image": None, "text": None}
    assert routing(client, alice, image=None, text=None).status_code == 200
    assert client.get("/api/llm", headers=alice).json()["routing"] == before["routing"]
    assert any(e["action"] == "llm_routing.changed" for e in client.get("/api/audit", headers=alice).json())


def test_only_owners_choose_the_primary_provider(client):
    alice = signup(client, "a@example.com")
    code = client.post("/api/workspaces/current/invites", json={"role": "member"}, headers=alice).json()["code"]
    carol = signup(client, "c@example.com", invite_code=code)
    assert routing(client, carol, image="openai").status_code == 403
    assert routing(client, alice, image="other").status_code == 422
    assert client.put("/api/llm/routing", json={"image": "openai"}).status_code == 401


@pytest.mark.parametrize("provider", ["openai", "anthropic", "openrouter"])
def test_keys_for_the_new_providers_make_their_models_ready(client, provider):
    alice = signup(client, "a@example.com")
    assert add(client, alice, provider=provider).status_code == 201
    models = client.get("/api/llm", headers=alice).json()["models"]
    assert {m["provider"] for m in models if m["ready"]} == {provider}


def test_each_server_key_is_listed_without_any_of_its_characters(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "first-server-secret,second-server-secret")
    shown = client.get("/api/llm", headers=signup(client, "a@example.com"))
    keys = shown.json()["providers"][0]["keys"]
    assert [k["label"] for k in keys] == ["Server key 1 (GEMINI_API_KEY)", "Server key 2 (GEMINI_API_KEY)"]
    assert "server-secret" not in shown.text
