import asyncio

import fakeredis
import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from rcm import api, auth, config, realtime
from rcm.db import SessionLocal, utcnow
from rcm.digest import watcher_messages
from rcm.models import Audit, Run, Site, User, Watch
from rcm.worker import claim

ADMIN = {"X-Admin-Token": "test-token"}


@pytest.fixture(scope="module")
def client():
    with TestClient(api.app) as c:
        yield c


@pytest.fixture(autouse=True)
def no_dns(monkeypatch):
    monkeypatch.setattr(api, "ensure_public", lambda url: None)


def make_done_audit(url: str, tracked: bool = True, **fields) -> tuple[int, int]:
    with SessionLocal() as s:
        site = Site(url=url, name=url.split("//")[1].strip("/"), tracked=tracked)
        s.add(site)
        s.flush()
        a = Audit(site_id=site.id, status="done", finished_at=utcnow(), banner_found=True, clicks_accept=1,
                  clicks_reject=2, trackers_before=[], progress=["Opening", "Done"], **fields)
        s.add(a)
        s.commit()
        return site.id, a.id


def test_check_queues_with_priority_and_reuses(client):
    r = client.post("/api/check", json={"url": "check-one.example"})
    assert r.status_code == 202 and r.json()["reused"] is False
    again = client.post("/api/check", json={"url": "https://check-one.example/"})
    assert again.json() == {**r.json(), "reused": True}
    with SessionLocal() as s:
        a = s.get(Audit, r.json()["audit_id"])
        assert a.priority > 0 and a.site.tracked is False
    # One-off checks stay out of the weekly list and the headline numbers.
    assert "https://check-one.example/" not in {x["url"] for x in client.get("/api/sites").json()}


def test_priority_jobs_are_claimed_first(client):
    with SessionLocal() as s:
        for job in s.query(Audit).filter(Audit.status == "queued"):
            job.status = "error"
        site = Site(url="https://claim.example/")
        s.add(site)
        s.flush()
        s.add_all([Audit(site_id=site.id, priority=0), Audit(site_id=site.id, priority=10)])
        s.commit()
    [first] = claim(1)
    with SessionLocal() as s:
        assert s.get(Audit, first).priority == 10


def test_check_rate_limit(client, monkeypatch):
    monkeypatch.setattr(config, "CHECK_LIMIT_PER_HOUR", 2)
    realtime._memory_hits.clear()
    codes = [client.post("/api/check", json={"url": f"limit-{i}.example"}).status_code for i in range(3)]
    assert codes == [202, 202, 429]


def test_rate_limit_with_redis():
    async def go():
        realtime.set_client(fakeredis.FakeAsyncRedis(decode_responses=True))
        try:
            return [await realtime.allow("k", 2, 60) for _ in range(3)]
        finally:
            realtime.set_client(None)

    assert asyncio.run(go()) == [True, True, False]


def test_websocket_streams_steps_then_result(client):
    _, audit_id = make_done_audit("https://stream.example/")
    with client.websocket_connect(f"/api/ws/audits/{audit_id}") as ws:
        events = [ws.receive_json() for _ in range(3)]
    assert [e["type"] for e in events] == ["step", "step", "done"]
    assert events[2]["audit"]["clicks_reject"] == 2


def test_lookup_for_extension(client):
    site_id, _ = make_done_audit("https://www.lookup.example/")
    r = client.get("/api/lookup", params={"host": "lookup.example"}).json()
    assert r["found"] and r["site"]["id"] == site_id and r["site"]["latest"]["clicks_reject"] == 2
    assert client.get("/api/lookup", params={"host": "nothing.example"}).json()["found"] is False
    assert client.get("/api/lookup", params={"host": "bad host!"}).status_code == 400


def test_labels_and_agreement(client):
    _, a1 = make_done_audit("https://label-a.example/")
    _, a2 = make_done_audit("https://label-b.example/")
    assert client.get("/api/labels/sample").status_code == 401
    sample = client.get("/api/labels/sample", headers=ADMIN).json()
    assert sample and "clicks_reject" not in sample[0]  # blind: crawler answers hidden
    before = client.get("/api/labels/agreement").json()["summary"]["labelled"]
    client.post("/api/labels", headers=ADMIN, json={"audit_id": a1, "banner_found": True, "clicks_accept": 1,
                                                    "clicks_reject": 2})
    client.post("/api/labels", headers=ADMIN, json={"audit_id": a2, "banner_found": True, "clicks_accept": 1,
                                                    "clicks_reject": 3, "notes": "had to untick one box"})
    result = client.get("/api/labels/agreement").json()
    assert result["summary"]["labelled"] == before + 2
    assert [d["audit_id"] for d in result["disagreements"]][-1] == a2


def test_metrics_endpoint(client):
    client.get("/api/health")
    text = client.get("/metrics").text
    assert "rcm_queue_audits" in text and "rcm_http_requests_total" in text


def test_sign_in_disabled_without_config(client):
    assert client.get("/api/auth/me").json() == {"enabled": False, "user": None}
    assert client.get("/api/auth/login", follow_redirects=False).status_code == 503


@respx.mock
def test_github_sign_in_and_watch(client, monkeypatch):
    for key, value in (("GITHUB_CLIENT_ID", "cid"), ("GITHUB_CLIENT_SECRET", "secret"), ("SESSION_SECRET", "s" * 32)):
        monkeypatch.setattr(config, key, value)
    respx.post(auth.TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "gho_test"}))
    respx.get(f"{auth.API_URL}/user").mock(return_value=httpx.Response(200, json={"id": 4242, "login": "octo"}))
    respx.get(f"{auth.API_URL}/user/emails").mock(return_value=httpx.Response(
        200, json=[{"email": "octo@example.com", "primary": True, "verified": True}]))

    login = client.get("/api/auth/login", follow_redirects=False)
    assert login.status_code == 307 and "github.com/login/oauth/authorize" in login.headers["location"]
    state = login.cookies[auth.STATE_COOKIE]
    assert client.get("/api/auth/callback", params={"code": "c", "state": "wrong"},
                      follow_redirects=False).status_code == 400
    done = client.get("/api/auth/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert done.status_code == 307
    assert client.get("/api/auth/me").json()["user"] == {"login": "octo", "has_email": True}

    site_id, _ = make_done_audit("https://watched.example/", tracked=False)
    assert client.post(f"/api/sites/{site_id}/watch").json()["watching"] is True
    assert [w["id"] for w in client.get("/api/watches").json()] == [site_id]
    assert client.get(f"/api/sites/{site_id}").json()["watching"] is True
    client.cookies.clear()
    assert client.post(f"/api/sites/{site_id}/watch").status_code == 401


def test_watchers_get_told_about_changes():
    with SessionLocal() as s:
        user = User(github_id=777, login="w", email="w@example.com")
        site = Site(url="https://changes.example/")
        s.add_all([user, site])
        s.flush()
        s.add(Watch(user_id=user.id, site_id=site.id))
        s.add(Audit(site_id=site.id, status="done", banner_found=True, clicks_reject=3, trackers_before=[]))
        run = Run(kind="weekly", n_sites=1)
        s.add(run)
        s.flush()
        s.add(Audit(site_id=site.id, run_id=run.id, status="done", banner_found=True, clicks_reject=1,
                    trackers_before=[]))
        s.commit()
        [(to, subject, body)] = watcher_messages(s, run)
    assert to == "w@example.com" and "changes.example" in subject and "clicks to reject 3 -> 1" in body
