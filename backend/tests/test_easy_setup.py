"""Easy setup: scanning a site, drafting a journey from a plain description, and testing a success check.

The demo shop is served locally and registered as an external application (ALLOW_PRIVATE_TARGETS=1), so the same
guarded browser path as a real external site is used. The LLM is a test double.
"""

import pytest
from fastapi.testclient import TestClient

from app import scan
from app.api import targets
from fakes import FakeLLM, ScriptedUser
from run_agent import serve_shop

SHOP = serve_shop()

class DraftingLLM(FakeLLM):
    """Answers journey drafts: first with a start page that was not scanned (rejected by the check), then properly."""

    def __init__(self):
        super().__init__()
        self.draft_replies = 0

    def reply(self, schema, prompt):
        if schema is targets.JourneyDraft:
            self.draft_replies += 1
            start = "nowhere.html" if self.draft_replies == 1 else "index.html"
            return {"name": "Buy a product", "goal": "Buy any product and finish checkout.", "start_path": start,
                    "finish_path": "done.html", "success": {"url_contains": "done.html", "text_contains": "",
                                                            "selector": "#x"},
                    "test_data": {"card": "4242 4242 4242 4242"}, "max_steps": 30, "expected_max_pages": 6,
                    "explanation": "Done when the confirmation page opens."}
        return super().reply(schema, prompt)

    async def complete(self, role, schema, system, prompt, *, check=None, **options):
        try:
            return await super().complete(role, schema, system, prompt, check=check, **options)
        except ValueError:  # the real gateway asks the model again after an invalid reply
            return await super().complete(role, schema, system, prompt, check=check, **options)

@pytest.fixture
def client(tmp_path, monkeypatch):
    for name, value in {"RUNS_DIR": str(tmp_path), "RUN_TOKEN": "", "SUPABASE_URL": "", "SUPABASE_KEY": "",
                        "WORKER_ENABLED": "0", "ALLOW_PRIVATE_TARGETS": "1", "SECRET_KEY": "test-secret",
                        "GEMINI_API_KEY": "", "GROQ_API_KEY": "", "ALLOW_SIGNUP": "1"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("app.pipeline.LLMDecider", lambda gateway: ScriptedUser())
    from app.main import app
    with TestClient(app) as c:
        app.state.gateway = DraftingLLM()
        yield c

def setup(client) -> tuple[dict, str, str]:
    r = client.post("/api/auth/register", json={"email": "s@example.com", "password": "correct horse", "name": "S"})
    who = {"Authorization": f"Bearer {r.json()['token']}"}
    app = client.post("/api/applications", headers=who, json={
        "name": "Shop", "environments": [{"name": "Default", "base_url": f"{SHOP}/v1"}]}).json()
    return who, app["id"], app["environments"][0]["id"]

def test_scan_draft_and_check_success(client):
    who, app_id, env_id = setup(client)
    base = f"/api/applications/{app_id}/environments/{env_id}"

    found = client.post(f"{base}/scan", headers=who, json={"start_path": "index.html"}).json()
    assert found["ok"], found
    paths = [p["path"] for p in found["pages"]]
    assert paths[0] == "index.html" and 1 < len(paths) <= scan.MAX_PAGES
    assert all("://" not in p for p in paths)  # relative to the environment, never another site
    assert client.post(f"{base}/scan", headers=who, json={"start_path": "https://evil.test/"}).status_code == 422

    body = {"application_id": app_id, "description": "Buy something", "pages": found["pages"]}
    drafted = client.post("/api/journeys/draft", headers=who, json=body)
    assert drafted.status_code == 200, drafted.text
    draft = drafted.json()["draft"]
    assert draft["start_path"] == "index.html" and draft["success"]["selector"] == ""  # second, valid reply
    assert client.app.state.gateway.draft_replies == 2

    # the draft is a valid journey once the user saves it
    journey = {k: draft[k] for k in ("name", "goal", "start_path", "success", "test_data", "max_steps",
                                     "expected_max_pages")}
    assert client.post("/api/journeys", headers=who, json={**journey, "application_id": app_id}).status_code == 201

    ok = client.post(f"{base}/check-success", headers=who,
                     json={"path": "index.html", "success": {"url_contains": "index.html"}}).json()
    assert ok["ok"] and ok["matched"] and ok["failed"] == []
    miss = client.post(f"{base}/check-success", headers=who,
                       json={"path": "index.html", "success": {"url_contains": "index.html",
                                                               "text_contains": "no such text on the page"}}).json()
    assert miss["ok"] and not miss["matched"] and miss["failed"] == ["text_contains"]

def test_draft_needs_a_key_and_scan_runs_one_at_a_time(client, monkeypatch):
    who, app_id, env_id = setup(client)
    monkeypatch.setattr(client.app.state.gateway, "available", lambda role: [])
    pages = [{"path": "index.html", "title": "Shop"}]
    r = client.post("/api/journeys/draft", headers=who, json={"application_id": app_id, "description": "Buy it",
                                                              "pages": pages})
    assert r.status_code == 400 and "no LLM API key" in r.json()["detail"]

    scan._slot._value = 0  # as if a scan were running
    try:
        busy = client.post(f"/api/applications/{app_id}/environments/{env_id}/scan", headers=who, json={})
        assert busy.status_code == 429
    finally:
        scan._slot._value = 1

def test_relative_path():
    base = "http://shop.test/v1"
    assert scan.relative_path("http://shop.test/v1/cart.html#top", base) == "cart.html"
    assert scan.relative_path("http://www.shop.test/v1/a?b=1", base) == "a?b=1"
    assert scan.relative_path("http://shop.test/v2/cart.html", base) is None
    assert scan.relative_path("http://other.test/v1/cart.html", base) is None
