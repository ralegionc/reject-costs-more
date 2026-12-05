"""REST and WebSocket API for the dashboard and the browser extension.

Reads are public. Owner actions need the X-Admin-Token header. Watching a site needs GitHub sign-in.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import auth, config, metrics, queries, realtime
from .db import SessionLocal, as_utc, init_db, utcnow
from .models import Audit, Label, Run, Site, User, Watch
from .urlcheck import BadURL, ensure_public, normalise_site_url

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with SessionLocal() as session:
        queries.seed_if_empty(session)
    metrics.register_queue_collector()
    yield


app = FastAPI(title="Reject Costs More API", version="2.0.0", lifespan=lifespan)
app.include_router(auth.router)
# The browser extension calls the API from its own origin. Only public GET reads are allowed
# cross-origin, and never with cookies, so this opens nothing that is not already public.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_credentials=False)


@app.middleware("http")
async def record_metrics(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", "unmatched")
    metrics.HTTP_REQUESTS.labels(request.method, path, response.status_code).inc()
    metrics.HTTP_LATENCY.labels(request.method, path).observe(time.perf_counter() - start)
    return response


get_session = auth.get_session


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    if not config.ADMIN_TOKEN:
        raise HTTPException(403, "Owner actions are switched off: ADMIN_TOKEN is not set on the server.")
    if not x_admin_token or not hmac.compare_digest(x_admin_token, config.ADMIN_TOKEN):
        raise HTTPException(401, "Missing or wrong admin token.")


class AuditOut(BaseModel):
    id: int
    status: str
    run_id: int | None
    queued_at: datetime
    finished_at: datetime | None
    error: str | None
    final_url: str | None
    banner_found: bool | None
    cmp: str | None
    clicks_accept: int | None
    clicks_reject: int | None
    reject_first_layer: bool | None
    accept_path: list | None
    reject_path: list | None
    trackers_before: list | None
    trackers_after_reject: list | None
    cookies_before: int | None
    third_party_cookies_before: int | None
    screenshot: str | None
    interstitial: str | None
    prominence: dict | None
    reject_less_prominent: bool | None
    tracking_cookies_after_reject: list | None

    model_config = {"from_attributes": True}


class SiteOut(BaseModel):
    id: int
    url: str
    name: str | None
    category: str | None
    tracked: bool = True
    pending: str | None = None
    latest: AuditOut | None = None


class SiteDetail(SiteOut):
    audits: list[AuditOut]
    watching: bool = False


class SiteIn(BaseModel):
    url: str = Field(min_length=4, max_length=400)
    name: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=100)


class CheckIn(BaseModel):
    url: str = Field(min_length=4, max_length=400)


class LabelIn(BaseModel):
    audit_id: int
    banner_found: bool
    clicks_accept: int | None = Field(default=None, ge=1, le=50)
    clicks_reject: int | None = Field(default=None, ge=1, le=50)
    notes: str | None = Field(default=None, max_length=2000)


def _site_out(site: Site, latest: Audit | None, pending: str | None) -> SiteOut:
    return SiteOut(id=site.id, url=site.url, name=site.name, category=site.category, tracked=site.tracked,
                   pending=pending, latest=AuditOut.model_validate(latest) if latest else None)


def _validated_url(raw: str) -> str:
    try:
        url = normalise_site_url(raw)
        ensure_public(url)
    except BadURL as exc:
        raise HTTPException(422, str(exc)) from exc
    return url


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------- reads


@app.get("/api/health")
def health(session: Session = Depends(get_session)):
    session.execute(select(1))
    return {"ok": True}


@app.get("/api/summary")
def summary(session: Session = Depends(get_session)):
    return queries.summary(session)


@app.get("/api/sites", response_model=list[SiteOut])
def list_sites(session: Session = Depends(get_session)):
    latest = queries.latest_done_audits(session)
    pending = queries.pending_by_site(session)
    sites = session.scalars(select(Site).where(Site.tracked.is_(True)).order_by(Site.name, Site.url))
    return [_site_out(s, latest.get(s.id), pending.get(s.id)) for s in sites]


@app.get("/api/sites/{site_id}", response_model=SiteDetail)
def site_detail(site_id: int, session: Session = Depends(get_session), user: User | None = Depends(auth.optional_user)):
    site = session.get(Site, site_id)
    if not site:
        raise HTTPException(404, "No such site.")
    audits = list(session.scalars(select(Audit).where(Audit.site_id == site_id).order_by(Audit.id.desc()).limit(60)))
    latest = next((a for a in audits if a.status == "done"), None)
    pending = next((a.status for a in audits if a.status in ("queued", "running")), None)
    watching = bool(user and session.scalars(
        select(Watch).where(Watch.user_id == user.id, Watch.site_id == site_id)).first())
    base = _site_out(site, latest, pending)
    return SiteDetail(**base.model_dump(), audits=[AuditOut.model_validate(a) for a in audits], watching=watching)


@app.get("/api/audits/{audit_id}")
def audit_detail(audit_id: int, session: Session = Depends(get_session)):
    a = session.get(Audit, audit_id)
    if not a:
        raise HTTPException(404, "No such audit.")
    return {"site": {"id": a.site.id, "url": a.site.url, "name": a.site.name, "tracked": a.site.tracked},
            "progress": a.progress or [], "audit": AuditOut.model_validate(a)}


@app.get("/api/lookup")
def lookup(host: str = Query(min_length=3, max_length=253), session: Session = Depends(get_session)):
    """For the browser extension: the latest result for a hostname, if this site was ever audited."""
    host = host.lower().strip().removeprefix("www.")
    if not re.fullmatch(r"[a-z0-9.-]+", host):
        raise HTTPException(400, "Bad host name.")
    site = session.scalars(select(Site).where(or_(
        Site.url.like(f"%//{host}/%"), Site.url.like(f"%//www.{host}/%"))).order_by(Site.tracked.desc())).first()
    if not site:
        return {"found": False, "check_url": f"{config.PUBLIC_URL}/?check={host}"}
    latest = queries.latest_done_audits(session, tracked_only=False).get(site.id)
    return {"found": latest is not None, "site": _site_out(site, latest, None),
            "page_url": f"{config.PUBLIC_URL}/sites/{site.id}"}


@app.get("/api/runs")
def list_runs(session: Session = Depends(get_session)):
    runs = session.scalars(select(Run).order_by(Run.id.desc()).limit(30))
    return [{"id": r.id, "kind": r.kind, "started_at": r.started_at, "finished_at": r.finished_at,
             "n_sites": r.n_sites, "digest_sent": r.digest_sent} for r in runs]


_SCREENSHOT_NAME = re.compile(r"^[A-Za-z0-9._-]+\.(png|jpg)$")


@app.get("/api/screenshots/{name}")
def screenshot(name: str):
    if not _SCREENSHOT_NAME.match(name):
        raise HTTPException(400, "Bad file name.")
    path = os.path.join(config.SCREENSHOT_DIR, name)
    if not os.path.isfile(path):
        raise HTTPException(404, "No such screenshot.")
    return FileResponse(path, media_type="image/jpeg" if name.endswith(".jpg") else "image/png",
                        headers={"Cache-Control": "public, max-age=604800"})


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------------------------------------------------------------- live check of any site


@app.post("/api/check", status_code=202)
async def check_site(body: CheckIn, request: Request, session: Session = Depends(get_session)):
    """Audit any public site now. Recent results are reused; new checks are rate limited per visitor."""
    url = _validated_url(body.url)
    site = session.scalars(select(Site).where(Site.url == url)).first()
    if site:
        recent = session.scalars(
            select(Audit).where(Audit.site_id == site.id, Audit.status.in_(("queued", "running", "done")))
            .order_by(Audit.id.desc()).limit(1)).first()
        if recent and (recent.status != "done" or
                       as_utc(recent.finished_at) > utcnow() - timedelta(hours=config.CHECK_CACHE_HOURS)):
            return {"audit_id": recent.id, "site_id": site.id, "reused": True}

    if not await realtime.allow(f"rcm:check:{_client_ip(request)}", config.CHECK_LIMIT_PER_HOUR, 3600):
        raise HTTPException(429, f"Limit of {config.CHECK_LIMIT_PER_HOUR} new checks per hour reached. "
                                 "Try again later.")
    waiting = session.scalar(select(func.count(Audit.id)).where(Audit.status == "queued", Audit.priority > 0))
    if waiting >= config.MAX_PENDING_CHECKS:
        raise HTTPException(503, "Too many checks waiting right now. Try again in a few minutes.")

    if not site:
        site = Site(url=url, tracked=False)
        session.add(site)
        session.flush()
    audit = Audit(site_id=site.id, status="queued", priority=10, progress=["Waiting for a free browser"])
    session.add(audit)
    session.commit()
    return {"audit_id": audit.id, "site_id": site.id, "reused": False}


@app.websocket("/api/ws/audits/{audit_id}")
async def audit_stream(ws: WebSocket, audit_id: int):
    """Streams progress steps, then the final result. The database is polled every second as the
    source of truth; with Redis configured, a published step wakes the loop immediately."""
    await ws.accept()
    pubsub = None
    if (client := realtime.client()) is not None:
        pubsub = client.pubsub()
        await pubsub.subscribe(realtime.CHANNEL.format(audit_id))
    sent = 0
    deadline = time.monotonic() + 600
    try:
        while time.monotonic() < deadline:
            with SessionLocal() as session:
                a = session.get(Audit, audit_id)
                if not a:
                    await ws.send_json({"type": "error", "message": "No such audit."})
                    break
                steps = a.progress or []
                for message in steps[sent:]:
                    await ws.send_json({"type": "step", "message": message})
                sent = len(steps)
                if a.status in ("done", "error"):
                    await ws.send_json({"type": "done", "status": a.status,
                                        "audit": AuditOut.model_validate(a).model_dump(mode="json")})
                    break
            if pubsub:
                await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            else:
                await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        pass
    finally:
        if pubsub:
            await pubsub.unsubscribe()
            await pubsub.aclose()
    try:
        await ws.close()
    except RuntimeError:
        pass


# ---------------------------------------------------------------- watching (signed in)


@app.get("/api/watches", response_model=list[SiteOut])
def my_watches(user: User = Depends(auth.current_user), session: Session = Depends(get_session)):
    latest = queries.latest_done_audits(session, tracked_only=False)
    watches = session.scalars(select(Watch).where(Watch.user_id == user.id))
    return [_site_out(w.site, latest.get(w.site_id), None) for w in watches]


@app.post("/api/sites/{site_id}/watch", status_code=201)
def watch(site_id: int, user: User = Depends(auth.current_user), session: Session = Depends(get_session)):
    site = session.get(Site, site_id)
    if not site:
        raise HTTPException(404, "No such site.")
    if not site.tracked:
        site.tracked = True  # a watched site has to be re-audited weekly to notice changes
    if not session.scalars(select(Watch).where(Watch.user_id == user.id, Watch.site_id == site_id)).first():
        session.add(Watch(user_id=user.id, site_id=site_id))
    session.commit()
    return {"watching": True, "email": bool(user.email)}


@app.delete("/api/sites/{site_id}/watch")
def unwatch(site_id: int, user: User = Depends(auth.current_user), session: Session = Depends(get_session)):
    w = session.scalars(select(Watch).where(Watch.user_id == user.id, Watch.site_id == site_id)).first()
    if w:
        session.delete(w)
        session.commit()
    return {"watching": False}


# ---------------------------------------------------------------- owner actions


@app.post("/api/sites", response_model=SiteOut, status_code=201, dependencies=[Depends(require_admin)])
def add_site(body: SiteIn, session: Session = Depends(get_session)):
    url = _validated_url(body.url)
    existing = session.scalars(select(Site).where(Site.url == url)).first()
    if existing and existing.tracked:
        raise HTTPException(409, "That site is already in the list.")
    site = existing or Site(url=url)
    site.tracked, site.name, site.category = True, body.name or site.name, body.category or site.category
    session.add(site)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(409, "That site is already in the list.") from exc
    queries.enqueue(session, [site.id])
    session.commit()
    return _site_out(site, None, "queued")


@app.post("/api/sites/{site_id}/audit", status_code=202, dependencies=[Depends(require_admin)])
def audit_now(site_id: int, session: Session = Depends(get_session)):
    if not session.get(Site, site_id):
        raise HTTPException(404, "No such site.")
    if site_id in queries.pending_by_site(session):
        return {"queued": 0, "detail": "Already queued."}
    queries.enqueue(session, [site_id])
    session.commit()
    return {"queued": 1}


@app.post("/api/runs", status_code=202, dependencies=[Depends(require_admin)])
def run_all(session: Session = Depends(get_session)):
    run = queries.start_run(session, "manual")
    return {"run_id": run.id, "queued": run.n_sites}


@app.get("/api/labels/sample", dependencies=[Depends(require_admin)])
def label_sample(n: int = Query(default=50, ge=1, le=200), session: Session = Depends(get_session)):
    """The hand-check sample. Crawler answers are left out so the person labelling is not swayed."""
    done = {lab.audit_id: lab for lab in session.scalars(select(Label))}
    out = []
    for a in queries.label_sample(session, n):
        lab = done.get(a.id)
        out.append({"audit_id": a.id, "site": a.site.name or a.site.url, "url": a.site.url,
                    "screenshot": a.screenshot,
                    "label": None if not lab else {"banner_found": lab.banner_found, "clicks_accept": lab.clicks_accept,
                                                   "clicks_reject": lab.clicks_reject, "notes": lab.notes}})
    return out


@app.post("/api/labels", status_code=201, dependencies=[Depends(require_admin)])
def save_label(body: LabelIn, session: Session = Depends(get_session)):
    if not session.get(Audit, body.audit_id):
        raise HTTPException(404, "No such audit.")
    lab = session.scalars(select(Label).where(Label.audit_id == body.audit_id)).first() or Label(audit_id=body.audit_id)
    lab.banner_found = body.banner_found
    lab.clicks_accept = body.clicks_accept if body.banner_found else None
    lab.clicks_reject = body.clicks_reject if body.banner_found else None
    lab.notes = body.notes
    session.add(lab)
    session.commit()
    return {"saved": True}


@app.get("/api/labels/agreement")
def agreement(session: Session = Depends(get_session)):
    return queries.label_agreement(session)
