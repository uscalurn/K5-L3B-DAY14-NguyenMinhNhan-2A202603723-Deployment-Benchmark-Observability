"""Lazy Redis connections and bounded waits; startup works without Redis."""
import redis

from app.config import settings

r = redis.Redis.from_url(
    settings.redis_url, decode_responses=True,
    socket_connect_timeout=1, socket_timeout=1, retry_on_timeout=False,
)


def redis_healthy() -> bool:
    try:
        return bool(r.ping())
    except redis.RedisError:
        return False