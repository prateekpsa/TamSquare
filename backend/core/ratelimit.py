"""Redis token buckets for outbound calls to data sources (security.md §11).

One bucket per source slug, shared by every worker process. Limits come from
`sources_datasource` (per second and per day).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

import redis
from django.conf import settings

# KEYS[1] bucket key; ARGV: capacity, refill_per_second, now (float seconds), cost, ttl.
# Returns {allowed (0/1), wait_seconds as string}.
_BUCKET_LUA = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])
local state = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(state[1])
local ts = tonumber(state[2])
if tokens == nil then
  tokens = capacity
  ts = now
end
local elapsed = math.max(0, now - ts)
tokens = math.min(capacity, tokens + elapsed * rate)
local allowed = 0
local wait = 0
if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
else
  wait = (cost - tokens) / rate
end
redis.call('HSET', key, 'tokens', tostring(tokens), 'ts', tostring(now))
redis.call('EXPIRE', key, ttl)
return {allowed, tostring(wait)}
"""

# Daily quota: a counter per UTC day.
_DAILY_LUA = """
local current = redis.call('INCRBY', KEYS[1], ARGV[1])
if current == tonumber(ARGV[1]) then
  redis.call('EXPIRE', KEYS[1], 90000)
end
if current > tonumber(ARGV[2]) then
  redis.call('DECRBY', KEYS[1], ARGV[1])
  return 0
end
return 1
"""


class RateLimitExceeded(Exception):
    def __init__(self, slug: str, wait_seconds: float) -> None:
        super().__init__(f"rate limit for {slug}: retry in {wait_seconds:.1f}s")
        self.slug = slug
        self.wait_seconds = wait_seconds


class DailyQuotaExceeded(Exception):
    def __init__(self, slug: str) -> None:
        super().__init__(f"daily quota for {slug} is used up")
        self.slug = slug


@dataclass(frozen=True)
class Limits:
    per_second: Decimal | None = None
    per_day: int | None = None


@lru_cache(maxsize=1)
def _client() -> redis.Redis:
    return redis.Redis.from_url(settings.REDIS_URL)


class TokenBucketLimiter:
    """Blocking acquire with a maximum wait; raises if the wait would be longer."""

    def __init__(
        self,
        client: redis.Redis | None = None,
        prefix: str = "tam:ratelimit",
        max_wait_seconds: float = 30.0,
    ) -> None:
        self.client = client or _client()
        self.prefix = prefix
        self.max_wait_seconds = max_wait_seconds
        self._bucket = self.client.register_script(_BUCKET_LUA)
        self._daily = self.client.register_script(_DAILY_LUA)

    def try_acquire(self, slug: str, limits: Limits, cost: int = 1) -> float:
        """Take tokens if possible. Returns 0.0 on success, else the seconds to wait."""
        if limits.per_second is not None and limits.per_second > 0:
            rate = float(limits.per_second)
            capacity = max(1.0, rate)  # burst of at most one second of traffic
            allowed, wait = self._bucket(
                keys=[f"{self.prefix}:{slug}:bucket"],
                args=[capacity, rate, time.time(), cost, 3600],
            )
            if not int(allowed):
                return max(float(wait), 0.001)
        if limits.per_day is not None:
            day = time.strftime("%Y%m%d", time.gmtime())
            ok = self._daily(keys=[f"{self.prefix}:{slug}:day:{day}"], args=[cost, limits.per_day])
            if not int(ok):
                raise DailyQuotaExceeded(slug)
        return 0.0

    def acquire(self, slug: str, limits: Limits, cost: int = 1) -> None:
        deadline = time.monotonic() + self.max_wait_seconds
        while True:
            wait = self.try_acquire(slug, limits, cost)
            if wait == 0.0:
                return
            if time.monotonic() + wait > deadline:
                raise RateLimitExceeded(slug, wait)
            time.sleep(wait)
