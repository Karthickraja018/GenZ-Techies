"""Quick start adds each website and project once, and records that were added twice can be grouped.

The demo shop is served locally and registered as an external application (ALLOW_PRIVATE_TARGETS=1).
"""
import pytest
from fastapi.testclient import TestClient

from app.api.targets import site_key
from run_agent import serve_shop

SHOP = serve_shop()
TARGET = "/api/quick-start/target"


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name, value in {"RUNS_DIR": str(tmp_path), "RUN_TOKEN": "", "SUPABASE_URL": "", "SUPABASE_KEY": "",
                        "WORKER_ENABLED": "0", "ALLOW_PRIVATE_TARGETS": "1", "SECRET_KEY": "test-secret",
                        "GEMINI_API_KEY": "", "GROQ_API_KEY": "", "ALLOW_SIGNUP": "1"}.items():
        monkeypatch.setenv(name, value)
    from app.main import app
    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={"email": "q@example.com", "password": "correct horse", "name": "Q"})
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


def test_site_key():
    same = {site_key(u) for u in ("https://Example.com/", "http://www.example.com", "https://example.com:443")}
    assert same == {"example.com"}
    assert len({site_key(u) for u in ("https://example.com", "https://example.com/v2", "https://example.com:8443",
                                      "https://staging.example.com", "https://example.com/?shop=2")}) == 5


def test_the_same_website_and_project_are_added_once(client):
    first = client.post(TARGET, json={"url": f"{SHOP}/v1/", "project_name": "Acme"}).json()
    assert first["created"] == {"application": True, "project": True}
    assert first["application"]["project_id"] == first["project"]["id"]
    assert first["environment_id"] == first["application"]["environments"][0]["id"]

    again = client.post(TARGET, json={"url": f"{SHOP}/v1", "project_name": " ACME "}).json()
    assert again["created"] == {"application": False, "project": False}
    assert again["application"]["id"] == first["application"]["id"] and again["project"]["id"] == first["project"]["id"]

    picked = client.post(TARGET, json={"application_id": first["application"]["id"],
                                       "project_id": first["project"]["id"]}).json()
    assert picked["application"]["id"] == first["application"]["id"]

    other = client.post(TARGET, json={"url": f"{SHOP}/v2"}).json()  # another path is another website
    assert other["created"]["application"] and other["application"]["name"] != first["application"]["name"]
    assert len(client.get("/api/applications").json()) == 2 and len(client.get("/api/projects").json()) == 1


def test_nothing_is_added_when_a_check_fails(client):
    r = client.post(TARGET, json={"url": "http://127.0.0.1:9", "project_name": "Never"})
    assert r.status_code == 400 and "could not open" in r.json()["detail"]
    assert client.get("/api/applications").json() == [] and client.get("/api/projects").json() == []

    made = client.post(TARGET, json={"url": f"{SHOP}/v1", "project_name": "Old"}).json()
    client.patch(f"/api/applications/{made['application']['id']}", json={"archived": True})
    client.patch(f"/api/projects/{made['project']['id']}", json={"archived": True})
    assert client.post(TARGET, json={"url": f"{SHOP}/v1"}).status_code == 409
    assert client.post(TARGET, json={"url": f"{SHOP}/v2", "project_name": "old"}).status_code == 409
    assert len(client.get("/api/applications?include_archived=true").json()) == 1
    assert client.post(TARGET, json={"url": "ftp://example.com"}).status_code == 400


def test_duplicates_are_grouped_without_losing_journeys(client):
    def register(name, host_list=()):
        return client.post("/api/applications", json={"name": name, "environments": [
            {"name": "Default", "base_url": f"{SHOP}/v1", "allowed_hosts": list(host_list)}]}).json()

    keep, copy = register("first"), register("second", ["login.example.com"])
    journey = client.post("/api/journeys", json={"name": "Buy", "application_id": copy["id"],
                                                 "goal": "Buy a product",
                                                 "success": {"url_contains": "done.html"}}).json()
    groups = client.get("/api/applications/duplicates").json()
    assert [(g["keep"]["id"], [a["id"] for a in g["others"]]) for g in groups] == [(keep["id"], [copy["id"]])]
    assert client.post(TARGET, json={"url": f"{SHOP}/v1"}).json()["application"]["id"] == keep["id"]

    assert client.post("/api/applications/merge-duplicates").json() == {"merged": 1}
    assert [a["id"] for a in client.get("/api/applications?include_archived=true").json()] == [keep["id"]]
    assert client.get(f"/api/journeys/{journey['id']}").json()["application_id"] == keep["id"]
    assert client.get(f"/api/applications/{copy['id']}").json()["merged_into"] == keep["id"]  # old links work
    assert client.get(f"/api/applications/{keep['id']}").json()["environments"][0]["allowed_hosts"] == [
        "login.example.com"]
    assert client.get("/api/applications/duplicates").json() == []
    assert client.post("/api/applications/merge-duplicates").json() == {"merged": 0}
