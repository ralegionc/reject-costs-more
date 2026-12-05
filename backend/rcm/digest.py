"""The weekly message: what the latest run found and what changed since the week before."""

from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, queries
from .db import as_utc
from .models import Audit, Run, Site, Watch

log = logging.getLogger(__name__)

MAX_CHANGES = 25
MAX_FAILURES = 10


def _host(site: Site) -> str:
    return site.url.split("//", 1)[-1].strip("/")


def _fmt_clicks(n: int | None) -> str:
    return "no option" if n is None else str(n)


def site_changes(prev: Audit, cur: Audit) -> list[str]:
    notes = []
    if prev.banner_found != cur.banner_found:
        notes.append("banner appeared" if cur.banner_found else "banner disappeared")
    if cur.banner_found and prev.clicks_reject != cur.clicks_reject:
        notes.append(f"clicks to reject {_fmt_clicks(prev.clicks_reject)} -> {_fmt_clicks(cur.clicks_reject)}")
    if (prev.cmp or None) != (cur.cmp or None):
        notes.append(f"consent tool {prev.cmp or 'none'} -> {cur.cmp or 'none'}")
    before_prev = {r["domain"] for r in queries.full_trackers(prev.trackers_before)}
    before_cur = {r["domain"] for r in queries.full_trackers(cur.trackers_before)}
    if new := sorted(before_cur - before_prev):
        notes.append("new trackers before consent: " + ", ".join(new))
    if gone := sorted(before_prev - before_cur):
        notes.append("stopped before consent: " + ", ".join(gone))
    return notes


def build(session: Session, run: Run) -> tuple[str, str]:
    audits = list(session.scalars(select(Audit).where(Audit.run_id == run.id)))
    done = [a for a in audits if a.status == "done"]
    failed = [a for a in audits if a.status == "error"]
    s = queries.summary(session)
    when = as_utc(run.started_at).astimezone(config.TZ).strftime("%Y-%m-%d")

    lines = [
        f"Audited {len(done)} of {run.n_sites} sites" + (f" ({len(failed)} failed)" if failed else ""),
        f"- Banner shown: {s['banner_pct']}% of sites",
        f"- Reject on the first screen: {s['reject_first_layer_pct']}% of banners",
        f"- Median clicks: accept {s['median_clicks_accept']}, reject {s['median_clicks_reject']}",
        f"- No way to reject found: {s['no_reject_option']} sites",
        f"- Tracking before any click: {s['tracking_before_consent_pct']}% of sites",
        f"- Still tracking after reject: {s['tracking_after_reject']} sites",
    ]

    changes, compared = [], 0
    for cur in done:
        prev = session.scalars(
            select(Audit)
            .where(Audit.site_id == cur.site_id, Audit.status == "done", Audit.id < cur.id)
            .order_by(Audit.id.desc())
            .limit(1)
        ).first()
        compared += bool(prev)
        if prev and (notes := site_changes(prev, cur)):
            changes.append(f"- {_host(cur.site)}: " + "; ".join(notes))
    lines.append("")
    if changes:
        lines.append(f"Changes since the previous audit ({len(changes)}):")
        lines += changes[:MAX_CHANGES]
        if len(changes) > MAX_CHANGES:
            lines.append(f"...and {len(changes) - MAX_CHANGES} more on the dashboard")
    elif compared:
        lines.append(f"No changes since the previous audit ({compared} sites compared).")
    else:
        lines.append("First audit of these sites, so nothing to compare yet.")

    if failed:
        lines += ["", f"Failed ({len(failed)}): " + ", ".join(_host(a.site) for a in failed[:MAX_FAILURES])
                  + (" ..." if len(failed) > MAX_FAILURES else "")]
    lines += ["", f"Dashboard: {config.PUBLIC_URL}"]
    return f"Reject Costs More: {run.kind} audit of {when}", "\n".join(lines)


def send(subject: str, body: str) -> list[str]:
    sent = []
    if config.DISCORD_WEBHOOK_URL:
        text = f"**{subject}**\n{body}"
        if len(text) > 1990:
            text = text[:1900] + f"\n... (cut, full list at {config.PUBLIC_URL})"
        httpx.post(config.DISCORD_WEBHOOK_URL, json={"content": text}, timeout=20).raise_for_status()
        sent.append("discord")
    if config.SMTP_HOST and config.DIGEST_TO:
        send_email(config.DIGEST_TO, subject, body)
        sent.append("email")
    # Always keep a copy on disk, so a digest is never lost to a bad webhook or password.
    os.makedirs(config.DIGEST_DIR, exist_ok=True)
    stamp = subject.rsplit(" ", 1)[-1]
    with open(os.path.join(config.DIGEST_DIR, f"digest-{stamp}.txt"), "w", encoding="utf-8") as fh:
        fh.write(subject + "\n\n" + body + "\n")
    sent.append("file")
    return sent


def send_email(to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, config.DIGEST_FROM, to
    msg.set_content(body)
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as smtp:
        smtp.starttls()
        if config.SMTP_USER:
            smtp.login(config.SMTP_USER, config.SMTP_PASSWORD or "")
        smtp.send_message(msg)


def watcher_messages(session: Session, run: Run) -> list[tuple[str, str, str]]:
    """(email, subject, body) for each signed-in watcher whose site changed in this run."""
    out = []
    for cur in session.scalars(select(Audit).where(Audit.run_id == run.id, Audit.status == "done")):
        prev = session.scalars(
            select(Audit).where(Audit.site_id == cur.site_id, Audit.status == "done", Audit.id < cur.id)
            .order_by(Audit.id.desc()).limit(1)).first()
        notes = site_changes(prev, cur) if prev else []
        if not notes:
            continue
        host = _host(cur.site)
        for w in session.scalars(select(Watch).where(Watch.site_id == cur.site_id)):
            if w.user.email:
                body = "\n".join([f"{host} changed its cookie banner:", *[f"- {n}" for n in notes], "",
                                  f"Details: {config.PUBLIC_URL}/sites/{cur.site_id}",
                                  "You get this because you watch this site on Reject Costs More."])
                out.append((w.user.email, f"{host} changed its cookie banner", body))
    return out


def notify_watchers(session: Session, run: Run) -> int:
    if not config.SMTP_HOST:
        return 0
    messages = watcher_messages(session, run)
    for to, subject, body in messages:
        send_email(to, subject, body)
    return len(messages)
