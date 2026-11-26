"""Behavior and concurrency tests against a real, isolated Redis database."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import logging
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from app import auth, cost_guard, main, rate_limiter
from app.redis_client import r


@pytest.fixture
def isolated_budget(monkeypatch):
    key = "test:budget:" + uuid4().hex
    monkeypatch.setattr(cost_guard, "budget_key", lambda: key)
    yield key
    r.delete(key, key + ":pending")


def test_rate_limit_is_atomic_and_shared_between_threads():
    key = uuid4().hex
    def attempt(_):
        try:
            rate_limiter.check_rate_limit(key)
            return 200
        except HTTPException as exc:
            assert int(exc.headers["Retry-After"]) > 0
            return exc.status_code
    with ThreadPoolExecutor(max_workers=20) as pool:
        codes = list(pool.map(attempt, range(40)))
    assert codes.count(200) == 10
    assert codes.count(429) == 30


def test_concurrent_cost_reservations_cannot_overspend(monkeypatch, isolated_budget):
    monkeypatch.setattr(cost_guard, "settings", replace(cost_guard.settings, daily_budget_usd=1))
    monkeypatch.setattr(cost_guard, "PRICE_INPUT_PER_1K", .2)
    def attempt(_):
        try:
            reservation = cost_guard.reserve_cost(1000, 0)
        except HTTPException as exc:
            assert exc.status_code == 402
            return False
        cost_guard.record_cost(1000, 0, reservation=reservation)
        return True
    with ThreadPoolExecutor(max_workers=20) as pool:
        accepted = list(pool.map(attempt, range(50)))
    assert sum(accepted) == 5
    assert float(r.get(isolated_budget)) == pytest.approx(1)
    assert float(r.get(isolated_budget + ":pending")) == pytest.approx(0)


def test_auth_validation_errors_request_id_and_refund(monkeypatch, isolated_budget):
    key = uuid4().hex
    monkeypatch.setattr(auth, "settings", replace(auth.settings, agent_api_key=key))
    headers = {"X-API-Key": key, "X-Request-ID": "test-request-123"}
    with TestClient(main.app) as client:
        assert client.post("/ask", json={"question": "Hi"}).status_code == 401
        assert client.post("/ask", json={"question": "Hi"}, headers={"X-API-Key": "wrong"}).status_code == 401
        for payload in ({}, {"question": ""}, {"question": "  "}, {"question": 123}, {"question": "x" * 2001}):
            assert client.post("/ask", json=payload, headers=headers).status_code == 422
        def fail(_):
            raise RuntimeError("private upstream detail")
        monkeypatch.setattr(main, "llm_ask", fail)
        failed = client.post("/ask", json={"question": "Docker?"}, headers=headers)
        assert failed.status_code == 503
        assert "private upstream detail" not in failed.text
        assert float(r.get(isolated_budget + ":pending")) == pytest.approx(0)
        monkeypatch.setattr(main, "llm_ask", lambda _: "Container")
        response = client.post("/ask", json={"question": "Docker?"}, headers=headers)
        assert response.status_code == 200
        assert response.headers["X-Request-ID"] == "test-request-123"
        assert float(r.get(isolated_budget)) > 0


def test_redis_failure_keeps_liveness_and_returns_safe_errors(monkeypatch):
    key = uuid4().hex
    monkeypatch.setattr(auth, "settings", replace(auth.settings, agent_api_key=key))
    from redis.exceptions import ConnectionError
    def disconnected(*args, **kwargs):
        raise ConnectionError("private redis connection detail")
    monkeypatch.setattr(r, "ping", disconnected)
    monkeypatch.setattr(r, "eval", disconnected)
    with TestClient(main.app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
        response = client.post("/ask", json={"question": "Docker?"}, headers={"X-API-Key": key})
        assert response.status_code == 503
        assert "private redis" not in response.text


def test_json_formatter_escapes_multiline_and_quotes():
    message = 'Quoted "message"\nNext line'
    record = logging.LogRecord("test", logging.INFO, "", 1, message, (), None)
    formatted = main.JsonFormatter().format(record)
    assert len(formatted.splitlines()) == 1
    assert json.loads(formatted)["event"] == message
