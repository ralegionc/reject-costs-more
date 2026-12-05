"""Background worker: runs queued audits, starts the weekly run, and sends the digest when a run ends.

The audits table is the queue. On Postgres, claiming uses SELECT ... FOR UPDATE SKIP LOCKED, so
several worker containers can share it without running the same job twice.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import signal
import time
from datetime import datetime, timedelta

from playwright.async_api import Browser, async_playwright
from sqlalchemy import select

from . import config, digest, metrics, queries, realtime
from .crawler.audit import audit
from .db import SessionLocal, as_utc, init_db, utcnow
from .models import Audit, Run

log = logging.getLogger("rcm.worker")

POLL_SECONDS = 10
KEEP_SCREENSHOTS_PER_SITE = 8

_stop = asyncio.Event()


def last_weekly_slot(now_local: datetime) -> datetime:
    """The most recent scheduled weekly start at or before now (local time)."""
    days_back = (now_local.weekday() - config.WEEKLY_DAY) % 7
    slot = (now_local - timedelta(days=days_back)).replace(hour=config.WEEKLY_HOUR, minute=0, second=0,
                                                           microsecond=0)
    return slot - timedelta(days=7) if slot > now_local else slot


def maybe_start_weekly() -> None:
    """Start the weekly run if this week's slot has passed and no weekly run began after it.

    Checking 'has a run started since the slot' rather than 'is it 3 a.m. right now' means a
    worker that was down at the scheduled time still catches up when it comes back.
    """
    slot = last_weekly_slot(datetime.now(config.TZ))
    with SessionLocal() as session:
        last = session.scalars(select(Run).where(Run.kind == "weekly").order_by(Run.id.desc()).limit(1)).first()
        if last and as_utc(last.started_at) >= slot:
            return
        queries.start_run(session, "weekly")


def claim(n: int) -> list[int]:
    with SessionLocal() as session:
        jobs = list(
            session.scalars(
                select(Audit)
                .where(Audit.status == "queued")
                .order_by(Audit.priority.desc(), Audit.id)
                .limit(n)
                .with_for_update(skip_locked=True)
            )
        )
        for job in jobs:
            job.status, job.started_at, job.attempts = "running", utcnow(), job.attempts + 1
        session.commit()
        return [job.id for job in jobs]


def _slug(url: str) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", url.split("//", 1)[-1]).strip("_")[:80]


RESULT_FIELDS = (
    "final_url", "banner_found", "cmp", "clicks_accept", "clicks_reject", "reject_first_layer", "accept_path",
    "reject_path", "trackers_before", "trackers_after_reject", "cookies_before", "third_party_cookies_before",
    "interstitial", "prominence", "reject_less_prominent", "tracking_cookies_after_reject",
)


def _progress_writer(job_id: int):
    async def on_step(message: str) -> None:
        with SessionLocal() as session:
            job = session.get(Audit, job_id)
            job.progress = [*(job.progress or []), message]
            session.commit()
        await realtime.publish(job_id, {"type": "step", "message": message})

    return on_step


async def run_job(browser: Browser, job_id: int) -> None:
    with SessionLocal() as session:
        job = session.get(Audit, job_id)
        url = job.site.url
    name = f"a{job_id}-{_slug(url)}.jpg"
    path = os.path.join(config.SCREENSHOT_DIR, name)
    # Progress is only ever appended to: the live view streams it by position.
    started = time.perf_counter()
    try:
        result = await asyncio.wait_for(audit(url, browser, path, on_step=_progress_writer(job_id)),
                                        timeout=config.AUDIT_TIMEOUT_S)
    except Exception as exc:
        log.warning("audit %s of %s failed: %r", job_id, url, exc)
        metrics.AUDITS.labels("error").inc()
        with SessionLocal() as session:
            job = session.get(Audit, job_id)
            job.error = f"{type(exc).__name__}: {exc}"[:2000]
            job.status = "queued" if job.attempts < config.MAX_ATTEMPTS else "error"
            if job.status == "error":
                job.finished_at = utcnow()
                job.progress = [*(job.progress or []), f"Failed: {type(exc).__name__}"]
            session.commit()
        await realtime.publish(job_id, {"type": "status"})
        return
    metrics.AUDITS.labels("done").inc()
    metrics.AUDIT_SECONDS.observe(time.perf_counter() - started)
    with SessionLocal() as session:
        job = session.get(Audit, job_id)
        for key in RESULT_FIELDS:
            setattr(job, key, result.get(key))
        job.screenshot = name if os.path.exists(path) else None
        job.status, job.finished_at, job.error = "done", utcnow(), None
        session.commit()
    await realtime.publish(job_id, {"type": "status"})
    log.info("audit %s done: %s reject=%s accept=%s", job_id, url, result.get("clicks_reject"),
             result.get("clicks_accept"))


def prune_screenshots() -> None:
    with SessionLocal() as session:
        keep: dict[int, int] = {}
        for job in session.scalars(select(Audit).where(Audit.screenshot.is_not(None)).order_by(Audit.id.desc())):
            keep[job.site_id] = keep.get(job.site_id, 0) + 1
            if keep[job.site_id] > KEEP_SCREENSHOTS_PER_SITE:
                try:
                    os.remove(os.path.join(config.SCREENSHOT_DIR, job.screenshot))
                except FileNotFoundError:
                    pass
                job.screenshot = None
        session.commit()


def finish_runs() -> None:
    with SessionLocal() as session:
        for run in queries.mark_finished_runs(session):
            log.info("run %s finished", run.id)
            if run.kind == "weekly" and not run.digest_sent:
                subject, body = digest.build(session, run)
                try:
                    channels = digest.send(subject, body)
                    log.info("digest for run %s sent via %s", run.id, ", ".join(channels))
                except Exception as exc:
                    log.error("digest for run %s failed: %r", run.id, exc)
                try:
                    n = digest.notify_watchers(session, run)
                    if n:
                        log.info("emailed %s watcher(s) about changes in run %s", n, run.id)
                except Exception as exc:
                    log.error("watcher emails for run %s failed: %r", run.id, exc)
                run.digest_sent = True
                session.commit()
    prune_screenshots()


def requeue_interrupted() -> None:
    with SessionLocal() as session:
        for job in session.scalars(select(Audit).where(Audit.status == "running")):
            job.status = "queued"
        session.commit()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    os.makedirs(config.SCREENSHOT_DIR, exist_ok=True)
    init_db()
    metrics.register_queue_collector()
    try:
        from prometheus_client import start_http_server

        start_http_server(config.METRICS_PORT)
    except OSError as exc:
        log.warning("metrics port %s unavailable: %r", config.METRICS_PORT, exc)
    with SessionLocal() as session:
        queries.seed_if_empty(session)
    requeue_interrupted()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _stop.set)
        except NotImplementedError:  # Windows
            pass

    async with async_playwright() as p:
        browser = None
        while not _stop.is_set():
            if browser is None or not browser.is_connected():
                browser = await p.chromium.launch(args=["--disable-dev-shm-usage"])
            maybe_start_weekly()
            jobs = claim(config.WORKER_CONCURRENCY)
            if jobs:
                await asyncio.gather(*(run_job(browser, j) for j in jobs))
                continue
            finish_runs()
            try:
                await asyncio.wait_for(_stop.wait(), timeout=POLL_SECONDS)
            except asyncio.TimeoutError:
                pass
        if browser:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
