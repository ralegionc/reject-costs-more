"""Prometheus metrics. The API serves /metrics (kept off the public proxy by Caddy); the worker
serves its own on METRICS_PORT."""

from __future__ import annotations

from prometheus_client import Counter, Histogram
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.registry import REGISTRY, Collector
from sqlalchemy import func, select

from .db import SessionLocal, as_utc
from .models import Audit, Run

HTTP_REQUESTS = Counter("rcm_http_requests_total", "API requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram("rcm_http_request_seconds", "API request latency", ["method", "route"])
AUDITS = Counter("rcm_audits_total", "Audits finished by the worker", ["outcome"])
AUDIT_SECONDS = Histogram("rcm_audit_seconds", "Time to audit one site",
                          buckets=(5, 10, 20, 30, 45, 60, 90, 120, 180))


class QueueCollector(Collector):
    """Read at scrape time from the database, so any process reports the same numbers."""

    def collect(self):
        depth = GaugeMetricFamily("rcm_queue_audits", "Audits by status", labels=["status"])
        last = GaugeMetricFamily("rcm_last_weekly_run_finished_timestamp", "When the last weekly run finished")
        with SessionLocal() as session:
            counts = dict(session.execute(select(Audit.status, func.count()).group_by(Audit.status)).all())
            run = session.scalars(select(Run).where(Run.kind == "weekly", Run.finished_at.is_not(None))
                                  .order_by(Run.id.desc()).limit(1)).first()
        for status in ("queued", "running", "done", "error"):
            depth.add_metric([status], counts.get(status, 0))
        last.add_metric([], as_utc(run.finished_at).timestamp() if run else 0)
        yield depth
        yield last


_registered = False


def register_queue_collector() -> None:
    global _registered
    if not _registered:
        REGISTRY.register(QueueCollector())
        _registered = True
