"""Redis helpers. Redis is an optimisation here: failures degrade, never break requests."""

import json
import logging
import time
from functools import lru_cache
from typing import Any

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def client() -> redis.Redis:
    if not get_settings().redis_url:
        raise redis.ConnectionError("Redis is not configured")
    return redis.Redis.from_url(get_settings().redis_url, socket_timeout=2,
                                socket_connect_timeout=1, decode_responses=True, retry=Retry(NoBackoff(), 0))


def cache_get(key: str) -> Any | None:
    try:
        raw = client().get(key)
        return json.loads(raw) if raw else None
    except redis.RedisError:
        return None


def cache_set(key: str, value: Any, ttl: int) -> None:
    try:
        client().setex(key, ttl, json.dumps(value, default=str))
    except redis.RedisError:
        if get_settings().redis_url:
            log.warning("cache write skipped: redis unavailable")


_local: dict[str, int] = {}


def hit_rate_limit(key: str, limit: int, window_seconds: int = 60) -> bool:
    """Fixed-window counter; falls back to process memory when Redis is down."""
    bucket = f"rl:{key}:{int(time.time() // window_seconds)}"
    try:
        pipe = client().pipeline()
        pipe.incr(bucket)
        pipe.expire(bucket, window_seconds)
        return int(pipe.execute()[0]) > limit
    except redis.RedisError:
        if len(_local) > 5000:
            _local.clear()
        _local[bucket] = _local.get(bucket, 0) + 1
        return _local[bucket] > limit
