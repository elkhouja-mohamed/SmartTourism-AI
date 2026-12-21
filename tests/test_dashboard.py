"""Tests des routes du tableau de bord personnel."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_agent.state import Intent
from backend.api import routes_planning
from backend.database.auth_repository import add_history_entry
from backend.database.models import UserRecord
from backend.database.session import (
    build_session_factory,
    create_engine_for_url,
    get_db,
    init_db,
    session_scope,
)
from backend.main import app

PLACE = {
    "name": "Jardin Majorelle",
    "category": "attraction",
    "latitude": 31.641,
    "longitude": -8.003,
    "city": "Marrakech",
}

PROGRAM = {
    "destination": "Marrakech",
    "days": 1,
    "currency": "MAD",
    "budget": 1500.0,
    "items": [
        {
            "day": 1,
            "places": [PLACE],
            "restaurant": None,
            "accommodation": None,
            "activity": None,
            "opening_notes": [],
        }
    ],
}

BUDGET_REPORT = {
    "status": "ok",
    "currency": "MAD",
    "budget": 1500.0,
    "known_total": 0.0,
    "indicative_estimate": {"total": 120.0, "currency": "MAD"},
    "budget_status": "unverified",
    "indicative_status": "within_budget",
    "breakdown": {"lodging": 0.0, "food": 0.0, "activities": 0.0, "other": 0.0},
    "missing_price_items": ["Jardin Majorelle"],
    "unknown_expenses": ["Jardin Majorelle"],
    "errors": [],
}


@pytest.fixture
def dashboard_env():
    engine = create_engine_for_url("sqlite+pysqlite:///:memory:")
    init_db(engine)
    factory = build_session_factory(engine=engine)

    def override_get_db():
        session = factory()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        yield client, factory
    finally:
        app.dependency_overrides.clear()
        client.close()


def _signup(client: TestClient, email: str) -> dict[str, str]:
    response = client.post(
        "/api/auth/signup",
        json={
            "first_name": "Alice",
            "last_name": "Martin",
            "email": email,
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
    )
    assert response.status_code == 201
    token = response.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


def _fake_state(query: str) -> dict:
    return {
        "query": query,
        "language": "fr",
        "intent": Intent.TRIP_PLANNING,
        "confidence": 0.9,
        "analysis_source": "rules",
        "entities": {"destination": "Marrakech", "duration_days": 1},
        "places": [PLACE],
        "response": "Programme de 1 jour à Marrakech.",
        "steps": ["Planification"],
        "program": PROGRAM,
        "budget_report": BUDGET_REPORT,
        "budget_validation": {"valid": True, "warnings": [], "errors": []},
        "budget_alternatives": {"needed": False, "alternatives": []},
        "modification": None,
        "modification_result": None,
        "tool_results": [],
    }


def test_dashboard_requires_authentication(dashboard_env):
    client, _ = dashboard_env
    assert client.get("/api/dashboard").status_code == 401


def test_dashboard_returns_empty_state_for_new_user(dashboard_env):
    client, _ = dashboard_env
    headers = _signup(client, "alice@example.com")

    response = client.get("/api/dashboard", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["user"]["email"] == "alice@example.com"
    assert data["stats"] == {
        "conversations": 0,
        "messages": 0,
        "history_entries": 0,
        "trip_plans": 0,
        "destinations": 0,
    }
    assert data["recent_history"] == []
    assert data["recent_conversations"] == []
    assert data["latest_plan"] is None


def test_dashboard_aggregates_plan_and_history(dashboard_env, monkeypatch):
    client, factory = dashboard_env
    headers = _signup(client, "alice@example.com")
    monkeypatch.setattr(
        routes_planning,
        "run_agent",
        lambda query, **kwargs: _fake_state(query),
    )

    plan_response = client.post(
        "/api/planning/plan",
        json={"destination": "Marrakech", "days": 1, "budget": 1500},
        headers=headers,
    )
    assert plan_response.status_code == 201
    conversation_id = plan_response.json()["conversation"]["id"]

    with session_scope(factory) as session:
        user = session.scalar(
            select(UserRecord).where(UserRecord.email == "alice@example.com")
        )
        add_history_entry(
            session,
            user_id=user.id,
            activity_type="restaurants",
            request="Où manger à Marrakech ?",
            response="Voici des restaurants.",
            destination="Marrakech",
        )
        session.commit()

    response = client.get("/api/dashboard", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["stats"]["conversations"] == 1
    assert data["stats"]["messages"] == 2
    assert data["stats"]["history_entries"] == 2
    assert data["stats"]["trip_plans"] == 1
    assert data["stats"]["destinations"] == 1
    assert len(data["recent_history"]) == 2
    assert data["recent_history"][0]["request"] == "Où manger à Marrakech ?"
    assert len(data["recent_conversations"]) == 1
    assert data["recent_conversations"][0]["id"] == conversation_id
    latest = data["latest_plan"]
    assert latest["conversation_id"] == conversation_id
    assert latest["program"]["destination"] == "Marrakech"
    assert latest["budget_report"]["currency"] == "MAD"
    assert latest["budget_validation"]["valid"] is True
    assert latest["places"][0]["name"] == "Jardin Majorelle"


def test_dashboard_is_isolated_between_users(dashboard_env, monkeypatch):
    client, _ = dashboard_env
    alice = _signup(client, "alice@example.com")
    bob = _signup(client, "bob@example.com")
    monkeypatch.setattr(
        routes_planning,
        "run_agent",
        lambda query, **kwargs: _fake_state(query),
    )

    assert (
        client.post(
            "/api/planning/plan",
            json={"destination": "Marrakech", "days": 1},
            headers=alice,
        ).status_code
        == 201
    )

    bob_dashboard = client.get("/api/dashboard", headers=bob)
    assert bob_dashboard.status_code == 200
    data = bob_dashboard.json()
    assert data["stats"]["conversations"] == 0
    assert data["stats"]["messages"] == 0
    assert data["stats"]["history_entries"] == 0
    assert data["recent_history"] == []
    assert data["recent_conversations"] == []
    assert data["latest_plan"] is None
