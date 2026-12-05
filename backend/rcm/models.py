from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, utcnow


class Site(Base):
    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)
    name: Mapped[str | None] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(100))
    # False for one-off checks typed into the public "check any site" box: audited once, not weekly.
    tracked: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    audits: Mapped[list["Audit"]] = relationship(back_populates="site", order_by="Audit.id")


class Run(Base):
    """One batch of audits: the weekly crawl, or a manual 'audit everything now'."""

    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # weekly | manual
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    n_sites: Mapped[int] = mapped_column(Integer, default=0)
    digest_sent: Mapped[bool] = mapped_column(Boolean, default=False)


class Audit(Base):
    """One visit to one site. The table doubles as the job queue: status 'queued' rows are work to do."""

    __tablename__ = "audits"

    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|done|error
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # live checks jump the queue
    progress: Mapped[list | None] = mapped_column(JSON)  # step messages, streamed to the live view
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)

    final_url: Mapped[str | None] = mapped_column(String(500))
    banner_found: Mapped[bool | None] = mapped_column(Boolean)
    cmp: Mapped[str | None] = mapped_column(String(50))
    clicks_accept: Mapped[int | None] = mapped_column(Integer)
    clicks_reject: Mapped[int | None] = mapped_column(Integer)
    reject_first_layer: Mapped[bool | None] = mapped_column(Boolean)
    accept_path: Mapped[list | None] = mapped_column(JSON)
    reject_path: Mapped[list | None] = mapped_column(JSON)
    # Lists of {"domain", "company", "requests", "denied_pings"}.
    trackers_before: Mapped[list | None] = mapped_column(JSON)
    trackers_after_reject: Mapped[list | None] = mapped_column(JSON)
    cookies_before: Mapped[int | None] = mapped_column(Integer)
    third_party_cookies_before: Mapped[int | None] = mapped_column(Integer)
    screenshot: Mapped[str | None] = mapped_column(String(300))
    # A non-cookie popup (language or region chooser) that had to be closed first; its button label.
    interstitial: Mapped[str | None] = mapped_column(String(120))
    # Size, contrast and styling of the first-screen accept and reject buttons.
    prominence: Mapped[dict | None] = mapped_column(JSON)
    reject_less_prominent: Mapped[bool | None] = mapped_column(Boolean)
    # Known tracking cookies (_ga, _fbp, ...) that appeared after the reject click.
    tracking_cookies_after_reject: Mapped[list | None] = mapped_column(JSON)

    site: Mapped[Site] = relationship(back_populates="audits")


class Label(Base):
    """A person's own count for one audit, to measure how often the crawler agrees with a human."""

    __tablename__ = "labels"

    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audits.id"), unique=True)
    banner_found: Mapped[bool] = mapped_column(Boolean)
    clicks_accept: Mapped[int | None] = mapped_column(Integer)
    clicks_reject: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    audit: Mapped[Audit] = relationship()


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    github_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    login: Mapped[str] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Watch(Base):
    """A signed-in user asked to be told when this site's banner changes."""

    __tablename__ = "watches"
    __table_args__ = (UniqueConstraint("user_id", "site_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[User] = relationship()
    site: Mapped[Site] = relationship()
