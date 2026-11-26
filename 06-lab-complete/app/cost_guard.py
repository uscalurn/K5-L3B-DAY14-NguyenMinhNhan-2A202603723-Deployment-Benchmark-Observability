"""Global daily cost in Redis, with atomic reservations before generation."""
from datetime import datetime, timezone

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

PRICE_INPUT_PER_1K = settings.price_input_per_1k
PRICE_OUTPUT_PER_1K = settings.price_output_per_1k

RESERVE_SCRIPT = """
local spent = tonumber(redis.call('GET', KEYS[1]) or '0')
local pending = tonumber(redis.call('GET', KEYS[2]) or '0')
if spent + pending + tonumber(ARGV[1]) > tonumber(ARGV[2]) then return 0 end
redis.call('INCRBYFLOAT', KEYS[2], ARGV[1])
redis.call('EXPIRE', KEYS[2], 172800)
return 1
"""


def budget_key() -> str:
    return "budget:" + datetime.now(timezone.utc).strftime("%Y-%m-%d")


def check_budget() -> None:
    if float(r.get(budget_key()) or 0) >= settings.daily_budget_usd:
        raise HTTPException(402, "Daily budget exceeded")


def token_cost(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * PRICE_INPUT_PER_1K + output_tokens * PRICE_OUTPUT_PER_1K) / 1000


def reserve_cost(input_tokens: int, max_output_tokens: int) -> tuple[str, float]:
    key = budget_key()
    estimate = token_cost(input_tokens, max_output_tokens)
    if not r.eval(RESERVE_SCRIPT, 2, key, key + ":pending", estimate, settings.daily_budget_usd):
        raise HTTPException(402, "Daily budget exceeded")
    return key, estimate


def record_cost(input_tokens: int, output_tokens: int, *, reservation=None) -> float:
    cost = token_cost(input_tokens, output_tokens)
    key = reservation[0] if reservation else budget_key()
    with r.pipeline() as pipe:
        pipe.incrbyfloat(key, cost)
        pipe.expire(key, 172800)
        if reservation:
            pipe.incrbyfloat(key + ":pending", -reservation[1])
        pipe.execute()
    return cost


def release_cost(reservation: tuple[str, float]) -> None:
    r.incrbyfloat(reservation[0] + ":pending", -reservation[1])