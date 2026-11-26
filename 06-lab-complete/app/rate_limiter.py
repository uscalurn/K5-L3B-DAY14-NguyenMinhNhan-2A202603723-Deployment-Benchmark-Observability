"""Atomic sliding window shared across workers, containers and restarts."""
import hashlib
import uuid

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

# Redis time avoids clock skew; Lua prevents concurrent workers taking one slot.
WINDOW_SCRIPT = """
local clock = redis.call('TIME')
local now = tonumber(clock[1]) + tonumber(clock[2]) / 1000000
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - 60)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[1]) then
    local first = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    return math.max(1, math.ceil(tonumber(first[2]) + 60 - now))
end
redis.call('ZADD', KEYS[1], now, ARGV[2])
redis.call('EXPIRE', KEYS[1], 60)
return 0
"""


def check_rate_limit(key: str) -> None:
    identity = hashlib.sha256(key.encode()).hexdigest()
    retry_after = r.eval(WINDOW_SCRIPT, 1, f"rate:{identity}",
                         settings.rate_limit_per_minute, uuid.uuid4().hex)
    if retry_after:
        raise HTTPException(429, "Rate limit exceeded", headers={"Retry-After": str(retry_after)})