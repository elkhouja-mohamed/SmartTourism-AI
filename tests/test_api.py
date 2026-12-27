import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from ai_agent.state import Intent
from backend.api import routes_agent
from backend.core.config import Settings
from backend.core.errors import (
    HEALTH_DATABASE_UNAVAILABLE,
    INTERNAL_ERROR_DETAIL,
    RATE_LIMIT_DETAIL,
)
from backend.core import http_middleware
from backend.core.rate_limit import reset_rate_limiter
from backend.database.session import get_db
from backend.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"]


def test_health_echoes_safe_request_id_and_replaces_unsafe_one():
    response = client.get("/health", headers={"X-Request-ID": "req-test-123"})
    assert response.headers["X-Request-ID"] == "req-test-123"

    replaced = client.get("/health", headers={"X-Request-ID": "bad id!"})
    generated = replaced.headers["X-Request-ID"]
    assert generated != "bad id!"
    assert len(generated) == 32
    assert generated.isalnum()


def test_health_db_reports_database_status():
    class WorkingDb:
        def execute(self, statement):
            return None

        def rollback(self):
            return None

    class BrokenDb:
        def __init__(self):
            self.rolled_back = False

        def execute(self, statement):
            raise RuntimeError("connexion refusée")

        def rollback(self):
            self.rolled_back = True

    def override_working():
        yield WorkingDb()

    app.dependency_overrides[get_db] = override_working
    try:
        healthy = client.get("/health/db")
        assert healthy.status_code == 200
        assert healthy.json() == {"status": "ok", "database": "ok"}
    finally:
        app.dependency_overrides.clear()

    broken = BrokenDb()

    def override_broken():
        yield broken

    app.dependency_overrides[get_db] = override_broken
    try:
        unhealthy = client.get("/health/db")
        assert unhealthy.status_code == 503
        assert unhealthy.json() == HEALTH_DATABASE_UNAVAILABLE
        assert "connexion refusée" not in unhealthy.text
        assert broken.rolled_back is True
    finally:
        app.dependency_overrides.clear()


def test_rate_limit_returns_429_and_exposes_headers(monkeypatch):
    settings = Settings(
        rate_limit_enabled=True,
        rate_limit_requests=2,
        rate_limit_window_seconds=60,
    )
    monkeypatch.setattr(http_middleware, "get_settings", lambda: settings)
    reset_rate_limiter()

    first = client.get("/api/auth/me")
    second = client.get("/api/auth/me")
    limited = client.get("/api/auth/me")

    assert first.status_code == 401
    assert first.headers["X-RateLimit-Limit"] == "2"
    assert first.headers["X-RateLimit-Remaining"] == "1"
    assert second.status_code == 401
    assert second.headers["X-RateLimit-Remaining"] == "0"

    assert limited.status_code == 429
    assert limited.json()["detail"] == RATE_LIMIT_DETAIL
    assert limited.headers["X-RateLimit-Limit"] == "2"
    assert limited.headers["X-RateLimit-Remaining"] == "0"
    assert int(limited.headers["Retry-After"]) >= 1
    assert limited.headers["X-Request-ID"]

    reset_rate_limiter()
    assert client.get("/api/auth/me").status_code == 401


def test_unhandled_exception_returns_generic_500_with_request_id():
    def broken_db():
        raise RuntimeError("secret interne")
        yield

    app.dependency_overrides[get_db] = broken_db
    safe_client = TestClient(app, raise_server_exceptions=False)
    try:
        response = safe_client.get(
            "/api/history",
            headers={"X-Request-ID": "req-boom"},
        )
    finally:
        app.dependency_overrides.clear()
        safe_client.close()

    assert response.status_code == 500
    assert response.json() == {
        "detail": INTERNAL_ERROR_DETAIL,
        "request_id": "req-boom",
    }
    assert "secret interne" not in response.text
    assert response.headers["X-Request-ID"] == "req-boom"


def test_json_logging_is_structured():
    script = (
        "from backend.core.config import Settings\n"
        "from backend.core.logging import configure_logging\n"
        "from loguru import logger\n"
        "configure_logging(Settings(log_json=True, log_level='INFO'))\n"
        "logger.bind(request_id='req-log').info('evenement test')\n"
    )
    project_root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    payload = json.loads(lines[-1])
    assert payload["record"]["message"] == "evenement test"
    assert payload["record"]["extra"]["request_id"] == "req-log"
    assert payload["record"]["level"]["name"] == "INFO"


def test_ask_agent_returns_structured_response(monkeypatch):
    def fake_run_agent(query):
        return {
            "query": query,
            "language": "fr",
            "intent": Intent.TOURISM_SEARCH,
            "confidence": 0.9,
            "analysis_source": "rules",
            "entities": {"destination": "Paris"},
            "places": [
                {
                    "name": "Tour Eiffel",
                    "category": "attraction",
                    "latitude": 48.8584,
                    "longitude": 2.2945,
                }
            ],
            "response": "Voici des lieux à visiter.",
            "steps": ["Étape 1"],
        }

    monkeypatch.setattr(routes_agent, "run_agent", fake_run_agent)

    response = client.post("/api/agent/ask", json={"query": "Que visiter à Paris ?"})

    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "tourism_search"
    assert data["analysis_source"] == "rules"
    assert data["entities"]["destination"] == "Paris"
    assert data["places"][0]["name"] == "Tour Eiffel"
    assert data["response"] == "Voici des lieux à visiter."


def test_ask_agent_rejects_empty_or_blank_query():
    assert client.post("/api/agent/ask", json={"query": ""}).status_code == 422
    assert client.post("/api/agent/ask", json={"query": "   "}).status_code == 422


def test_ask_agent_returns_non_empty_fallback_for_empty_llm_response(monkeypatch):
    monkeypatch.setattr(
        routes_agent,
        "run_agent",
        lambda query: {
            "query": query,
            "intent": Intent.GENERAL,
            "response": "  ",
        },
    )

    response = client.post("/api/agent/ask", json={"query": "Bonjour"})

    assert response.status_code == 200
    assert "reformuler" in response.json()["response"].lower()


def test_ask_agent_handles_internal_error(monkeypatch):
    def broken_run_agent(query):
        raise RuntimeError("Erreur simulée")

    monkeypatch.setattr(routes_agent, "run_agent", broken_run_agent)

    response = client.post("/api/agent/ask", json={"query": "Bonjour"})

    assert response.status_code == 500
    assert response.json()["detail"] == INTERNAL_ERROR_DETAIL
    assert "Erreur simulée" not in response.text


def test_llm_check_endpoint(monkeypatch):
    monkeypatch.setattr(
        routes_agent,
        "test_llm_connection",
        lambda: {"ok": True, "model": "gemini-test", "response": "OK"},
    )

    response = client.get("/api/agent/llm-check")

    assert response.status_code == 200
    assert response.json()["ok"] is True
