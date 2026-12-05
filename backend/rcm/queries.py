"""Database reads and writes shared by the API, the worker and the digest."""

from __future__ import annotations

import csv
import logging
import os
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import config
from .db import utcnow
from .models import Audit, Run, Site

log = logging.getLogger(__name__)


def enqueue(session: Session, site_ids: list[int], run_id: int | None = None) -> int:
    for site_id in site_ids:
        session.add(Audit(site_id=site_id, run_id=run_id, status="queued"))
    return len(site_ids)


def start_run(session: Session, kind: str) -> Run:
    site_ids = list(session.scalars(select(Site.id).where(Site.tracked.is_(True))))
    run = Run(kind=kind, n_sites=len(site_ids))
    session.add(run)
    session.flush()
    enqueue(session, site_ids, run.id)
    session.commit()
    log.info("started %s run %s with %s sites", kind, run.id, len(site_ids))
    return run


def latest_done_audits(session: Session, tracked_only: bool = True) -> dict[int, Audit]:
    """Most recent finished audit per site (only the weekly list unless tracked_only is False)."""
    newest = (
        select(Audit.site_id, func.max(Audit.id).label("id"))
        .where(Audit.status == "done")
        .group_by(Audit.site_id)
        .subquery()
    )
    query = select(Audit).join(newest, Audit.id == newest.c.id)
    if tracked_only:
        query = query.join(Site, Site.id == Audit.site_id).where(Site.tracked.is_(True))
    rows = session.scalars(query)
    return {a.site_id: a for a in rows}


def pending_by_site(session: Session) -> dict[int, str]:
    rows = session.execute(select(Audit.site_id, Audit.status).where(Audit.status.in_(("queued", "running"))))
    return {site_id: status for site_id, status in rows}


def full_trackers(rows: list[dict] | None) -> list[dict]:
    """Trackers that sent more than Google Consent Mode's cookieless 'denied' pings."""
    return [r for r in rows or [] if r["requests"] > r.get("denied_pings", 0)]


def summary(session: Session) -> dict:
    audits = list(latest_done_audits(session).values())
    with_banner = [a for a in audits if a.banner_found]
    reject_clicks = [a.clicks_reject for a in with_banner if a.clicks_reject is not None]
    accept_clicks = [a.clicks_accept for a in with_banner if a.clicks_accept is not None]

    def pct(n: int, d: int) -> float | None:
        return round(100 * n / d, 1) if d else None

    last_run = session.scalars(select(Run).order_by(Run.id.desc()).limit(1)).first()
    measured = [a for a in with_banner if a.reject_less_prominent is not None]
    return {
        "sites": session.scalar(select(func.count(Site.id)).where(Site.tracked.is_(True))),
        "audited": len(audits),
        "with_banner": len(with_banner),
        "banner_pct": pct(len(with_banner), len(audits)),
        "reject_first_layer_pct": pct(sum(1 for a in with_banner if a.reject_first_layer), len(with_banner)),
        "no_reject_option": sum(1 for a in with_banner if a.clicks_reject is None),
        "median_clicks_reject": median(reject_clicks) if reject_clicks else None,
        "median_clicks_accept": median(accept_clicks) if accept_clicks else None,
        "tracking_before_consent_pct": pct(sum(1 for a in audits if full_trackers(a.trackers_before)), len(audits)),
        "tracking_after_reject": sum(1 for a in with_banner if full_trackers(a.trackers_after_reject)),
        "reject_less_prominent_pct": pct(sum(1 for a in measured if a.reject_less_prominent), len(measured)),
        "prominence_measured": len(measured),
        "cookies_after_reject": sum(1 for a in with_banner if a.tracking_cookies_after_reject),
        "popup_first": sum(1 for a in audits if a.interstitial),
        "agreement": label_agreement(session)["summary"],
        "last_run": None
        if not last_run
        else {"id": last_run.id, "kind": last_run.kind, "started_at": last_run.started_at,
              "finished_at": last_run.finished_at},
    }


def seed_if_empty(session: Session) -> int:
    path = config.SEED_FILE
    if not path or not os.path.exists(path) or session.scalar(select(func.count(Site.id))):
        return 0
    added = 0
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            session.add(Site(url=row["url"].strip(), name=row.get("name") or None, category=row.get("category") or None))
            added += 1
    try:
        session.commit()
    except IntegrityError:  # another container seeded at the same moment
        session.rollback()
        return 0
    log.info("seeded %s sites from %s", added, path)
    return added


def mark_finished_runs(session: Session) -> list[Run]:
    """Close runs with no queued or running audits left; return them."""
    finished = []
    for run in session.scalars(select(Run).where(Run.finished_at.is_(None))):
        open_jobs = session.scalar(
            select(func.count(Audit.id)).where(Audit.run_id == run.id, Audit.status.in_(("queued", "running")))
        )
        if not open_jobs:
            run.finished_at = utcnow()
            finished.append(run)
    session.commit()
    return finished


LABEL_SAMPLE_SEED = 25  # fixed, so the sample stays the same between visits


def label_sample(session: Session, n: int = 50) -> list[Audit]:
    """A fixed random sample of the latest audits, for blind hand-checking."""
    import random

    audits = sorted(latest_done_audits(session).values(), key=lambda a: a.id)
    rng = random.Random(LABEL_SAMPLE_SEED)
    return rng.sample(audits, min(n, len(audits)))


def label_agreement(session: Session) -> dict:
    """How often the crawler matches the hand counts."""
    from .models import Label

    rows = []
    for label in session.scalars(select(Label)):
        a = label.audit
        same_banner = bool(a.banner_found) == label.banner_found
        both = same_banner and label.banner_found
        rows.append({
            "audit_id": a.id, "site": a.site.name or a.site.url, "url": a.site.url,
            "human": {"banner_found": label.banner_found, "clicks_accept": label.clicks_accept,
                      "clicks_reject": label.clicks_reject, "notes": label.notes},
            "crawler": {"banner_found": a.banner_found, "clicks_accept": a.clicks_accept,
                        "clicks_reject": a.clicks_reject},
            "banner_match": same_banner,
            "accept_match": same_banner and (not both or a.clicks_accept == label.clicks_accept),
            "reject_match": same_banner and (not both or a.clicks_reject == label.clicks_reject),
        })
    n = len(rows)
    full = sum(1 for r in rows if r["banner_match"] and r["accept_match"] and r["reject_match"])
    return {
        "summary": {
            "labelled": n,
            "banner_match": sum(r["banner_match"] for r in rows),
            "reject_match": sum(r["reject_match"] for r in rows),
            "full_match": full,
        },
        "disagreements": [r for r in rows if not (r["banner_match"] and r["accept_match"] and r["reject_match"])],
    }
