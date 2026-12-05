"""Settings, all read from environment variables so the same image runs locally and on the server."""

import os
from zoneinfo import ZoneInfo


def env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


DATABASE_URL = env("DATABASE_URL", "sqlite:///./rcm-dev.db")
DATA_DIR = env("DATA_DIR", "./data")
SCREENSHOT_DIR = os.path.join(DATA_DIR, "screenshots")
DIGEST_DIR = os.path.join(DATA_DIR, "digests")
SEED_FILE = env("SEED_FILE")

# Write endpoints (add a site, start a run) need this token. Unset means writes are switched off.
ADMIN_TOKEN = env("ADMIN_TOKEN")

# Weekly schedule, in local Quebec time. Monday is 0, Sunday is 6.
TZ = ZoneInfo(env("RCM_TIMEZONE", "America/Toronto"))
WEEKLY_DAY = int(env("WEEKLY_DAY", "6"))
WEEKLY_HOUR = int(env("WEEKLY_HOUR", "3"))

WORKER_CONCURRENCY = int(env("WORKER_CONCURRENCY", "2"))
AUDIT_TIMEOUT_S = int(env("AUDIT_TIMEOUT_S", "180"))
MAX_ATTEMPTS = int(env("MAX_ATTEMPTS", "2"))

# Where the weekly digest goes. Any combination works; with none set it is written to DIGEST_DIR.
DISCORD_WEBHOOK_URL = env("DISCORD_WEBHOOK_URL")
SMTP_HOST = env("SMTP_HOST")
SMTP_PORT = int(env("SMTP_PORT", "587"))
SMTP_USER = env("SMTP_USER")
SMTP_PASSWORD = env("SMTP_PASSWORD")
DIGEST_FROM = env("DIGEST_FROM", SMTP_USER)
DIGEST_TO = env("DIGEST_TO")

PUBLIC_URL = env("PUBLIC_URL", "http://localhost")

# Redis makes live progress instant and rate limits shared across API processes. Optional.
REDIS_URL = env("REDIS_URL")

# Public "check any site" box.
CHECK_LIMIT_PER_HOUR = int(env("CHECK_LIMIT_PER_HOUR", "5"))
CHECK_CACHE_HOURS = int(env("CHECK_CACHE_HOURS", "24"))
MAX_PENDING_CHECKS = int(env("MAX_PENDING_CHECKS", "20"))

# Sign in with GitHub (to watch sites). All three must be set, or sign-in is switched off.
GITHUB_CLIENT_ID = env("GITHUB_CLIENT_ID")
GITHUB_CLIENT_SECRET = env("GITHUB_CLIENT_SECRET")
SESSION_SECRET = env("SESSION_SECRET")

# Prometheus metrics port for the worker (the API serves /metrics itself).
METRICS_PORT = int(env("METRICS_PORT", "9100"))

# Run database migrations at startup. Turn off where a separate job runs them (Kubernetes).
RUN_MIGRATIONS = env("RUN_MIGRATIONS", "true").lower() != "false"
