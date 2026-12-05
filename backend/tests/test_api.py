import pytest
from fastapi.testclient import TestClient

from rcm import api

ADMIN = {"X-Admin-Token": "test-token"}


@pytest.fixture(scope="module")
def client():
    with TestClient(api.app) as c:
        yield c


@pytest.fixture
def no_dns(monkeypatch):
    monkeypatch.setattr(api, "ensure_public", lambda url: None)


def test_health(client):
    assert client.get("/api/health").json() == {"ok": True}


def test_writes_need_the_token(client):
    assert client.post("/api/sites", json={"url": "example.com"}).status_code == 401
    assert client.post("/api/sites", json={"url": "example.com"}, headers={"X-Admin-Token": "nope"}).status_code == 401


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://10.0.0.5", "localhost:8000", "ftp://example.com",
                                 "http://user:pw@example.com"])
def test_private_and_odd_urls_are_refused(client, url):
    assert client.post("/api/sites", json={"url": url}, headers=ADMIN).status_code == 422


def test_add_site_queues_an_audit(client, no_dns):
    r = client.post("/api/sites", json={"url": "Example.com", "name": "Example"}, headers=ADMIN)
    assert r.status_code == 201
    body = r.json()
    assert body["url"] == "https://example.com/" and body["pending"] == "queued"
    assert client.post("/api/sites", json={"url": "https://example.com"}, headers=ADMIN).status_code == 409
    listed = {s["url"]: s for s in client.get("/api/sites").json()}
    assert listed["https://example.com/"]["pending"] == "queued"


def test_run_all_and_summary(client, no_dns):
    client.post("/api/sites", json={"url": "example.org"}, headers=ADMIN)
    r = client.post("/api/runs", headers=ADMIN)
    assert r.status_code == 202 and r.json()["queued"] >= 2
    s = client.get("/api/summary").json()
    assert s["sites"] >= 2 and s["audited"] <= s["sites"] and s["last_run"]["kind"] == "manual"


def test_screenshot_names_are_checked(client):
    assert client.get("/api/screenshots/..%2F..%2Fetc%2Fpasswd").status_code in (400, 404)
    assert client.get("/api/screenshots/a1-x.exe").status_code == 400
    assert client.get("/api/screenshots/missing.jpg").status_code == 404
