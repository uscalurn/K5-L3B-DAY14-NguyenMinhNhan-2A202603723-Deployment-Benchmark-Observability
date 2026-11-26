"""Production mock agent: authenticated, stateless and observable."""
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from redis.exceptions import RedisError

from app.auth import verify_api_key
from app.config import settings
from app.cost_guard import check_budget, record_cost, release_cost, reserve_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import r, redis_healthy
from utils.mock_llm import MOCK_RESPONSES, ask as llm_ask


class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps({
            "ts": datetime.now(timezone.utc).isoformat(), "level": record.levelname,
            "event": record.getMessage(), **getattr(record, "fields", {}),
        }, ensure_ascii=False)


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logger = logging.getLogger("production_agent")
logger.handlers = [handler]
logger.propagate = False
logger.setLevel(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup", extra={"fields": {"environment": settings.environment}})
    yield
    # Uvicorn handles SIGTERM, stops accepts and drains in-flight requests before
    # entering cleanup. Do not replace its signal handler.
    r.close()
    logger.info("shutdown_complete")


app = FastAPI(title="Production AI Agent", lifespan=lifespan)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    supplied = request.headers.get("X-Request-ID", "")
    request_id = supplied if re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", supplied) else uuid.uuid4().hex
    request.state.request_id = request_id
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.error("internal_error", extra={"fields": {"request_id": request_id}})
        response = JSONResponse(status_code=500, content={"detail": "Internal server error"})
    response.headers["X-Request-ID"] = request_id
    route = request.scope.get("route")
    logger.info("http_request", extra={"fields": {
        "request_id": request_id, "method": request.method,
        "route": route.path if route else "unmatched", "status": response.status_code,
        "ms": round((time.perf_counter() - start) * 1000, 2),
    }})
    return response


@app.exception_handler(RedisError)
async def redis_unavailable(request: Request, exc: RedisError):
    return JSONResponse(status_code=503, content={"detail": "Storage temporarily unavailable"})


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = Field(default=None, max_length=128)

    @field_validator("question")
    @classmethod
    def reject_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must contain text")
        return value


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    if not redis_healthy():
        raise HTTPException(503, "Redis unavailable")
    return {"ready": True}


@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):
    check_rate_limit(api_key)
    check_budget()
    # Supplied mock has finite output strings. Reserve their maximum estimated
    # tokens so concurrent calls cannot overspend the shared daily budget.
    input_tokens = max(1, len(body.question) // 4)
    max_output = max(max(1, len(text) // 4) for texts in MOCK_RESPONSES.values() for text in texts)
    reservation = reserve_cost(input_tokens, max_output)
    try:
        answer = llm_ask(body.question)
    except Exception:
        release_cost(reservation)
        raise HTTPException(503, "LLM temporarily unavailable") from None
    record_cost(input_tokens, max(1, len(answer) // 4), reservation=reservation)
    return {"question": body.question, "answer": answer}