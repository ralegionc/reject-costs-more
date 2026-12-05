"""Live progress and rate limiting, with Redis when it is configured and in-process fallbacks when not.

The database is always the source of truth for an audit's progress; Redis pub/sub only wakes the
WebSocket the moment a new step lands instead of on the next one-second poll.
"""

from __future__ import annotations

import json
import logging
import time

from . import config

log = logging.getLogger(__name__)
CHANNEL = "rcm:audit:{}"

_client = None
_memory_hits: dict[str, tuple[int, float]] = {}


def client():
    global _client
    if _client is None and config.REDIS_URL:
        import redis.asyncio as aioredis

        _client = aioredis.from_url(config.REDIS_URL, decode_responses=True)
    return _client


def set_client(c) -> None:
    """Tests swap in a fake Redis."""
    global _client
    _client = c


async def publish(audit_id: int, event: dict) -> None:
    c = client()
    if not c:
        return
    try:
        await c.publish(CHANNEL.format(audit_id), json.dumps(event))
    except Exception as exc:
        log.warning("redis publish failed: %r", exc)


async def allow(key: str, limit: int, window_s: int) -> bool:
    """Fixed-window rate limit. True if this hit is within the limit."""
    c = client()
    if c:
        try:
            n = await c.incr(key)
            if n == 1:
                await c.expire(key, window_s)
            return n <= limit
        except Exception as exc:
            log.warning("redis rate limit failed, using memory: %r", exc)
    now = time.time()
    count, start = _memory_hits.get(key, (0, now))
    if now - start >= window_s:
        count, start = 0, now
    _memory_hits[key] = (count + 1, start)
    return count + 1 <= limit
