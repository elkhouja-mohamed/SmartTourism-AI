from fastapi.testclient import TestClient

from ai_agent.state import Intent
from backend.api import routes_agent
from backend.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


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


def test_ask_agent_handles_internal_error(monkeypatch):
    def broken_run_agent(query):
        raise RuntimeError("Erreur simulée")

    monkeypatch.setattr(routes_agent, "run_agent", broken_run_agent)

    response = client.post("/api/agent/ask", json={"query": "Bonjour"})

    assert response.status_code == 500
    assert "Erreur simulée" in response.json()["detail"]


def test_llm_check_endpoint(monkeypatch):
    monkeypatch.setattr(
        routes_agent,
        "test_llm_connection",
        lambda: {"ok": True, "model": "gemini-test", "response": "OK"},
    )

    response = client.get("/api/agent/llm-check")

    assert response.status_code == 200
    assert response.json()["ok"] is True
