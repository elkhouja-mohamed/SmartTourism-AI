"""Tests des routes de planification touristique et d'estimation budgétaire."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from ai_agent.state import Intent
from ai_agent.intent import extract_entities_from_rules
from backend.api import routes_planning
from backend.core.errors import INTERNAL_ERROR_DETAIL
from backend.database.models import (
    ConversationMessageRecord,
    ConversationRecord,
    UserHistoryRecord,
)
from backend.database.session import (
    build_session_factory,
    create_engine_for_url,
    get_db,
    init_db,
    session_scope,
)
from backend.main import app
from backend.schemas.planning import TripPlanRequest

PLACE = {
    "name": "Jardin Majorelle",
    "category": "attraction",
    "latitude": 31.641,
    "longitude": -8.003,
    "city": "Marrakech",
    "source_name": "OpenStreetMap (Overpass)",
    "source_url": "https://www.openstreetmap.org/node/1",
}

PROGRAM = {
    "destination": "Marrakech",
    "days": 2,
    "currency": "MAD",
    "budget": 2000.0,
    "items": [
        {
            "day": 1,
            "places": [PLACE],
            "restaurant": None,
            "accommodation": None,
            "activity": None,
            "opening_notes": [],
        },
        {
            "day": 2,
            "places": [],
            "restaurant": None,
            "accommodation": None,
            "activity": None,
            "opening_notes": [],
        },
    ],
}

BUDGET_REPORT = {
    "status": "ok",
    "destination": "Marrakech",
    "days": 2,
    "currency": "MAD",
    "budget": 2000.0,
    "known_total": 0.0,
    "known_items": [],
    "missing_price_items": ["Jardin Majorelle"],
    "unknown_expenses": ["Jardin Majorelle"],
    "indicative_estimate": {"total": 220.0, "currency": "MAD"},
    "budget_status": "unverified",
    "indicative_status": "within_budget",
    "breakdown": {"lodging": 0.0, "food": 0.0, "activities": 0.0, "other": 0.0},
    "daily_estimate": 0.0,
    "errors": [],
    "notes": [],
}


@pytest.fixture
def planning_env():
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
        "confidence": 0.95,
        "analysis_source": "rules",
        "entities": {
            "destination": "Marrakech",
            "duration_days": 2,
            "budget": 2000.0,
            "currency": "MAD",
            "interests": ["Culture"],
            "constraints": [],
        },
        "places": [PLACE],
        "response": "Programme indicatif de 2 jour(s) à Marrakech :\nJour 1 ...",
        "steps": ["Planification: 5 outil(s) sélectionné(s)"],
        "program": PROGRAM,
        "budget_report": BUDGET_REPORT,
        "budget_validation": {"valid": False, "warnings": [], "errors": []},
        "budget_alternatives": {"needed": False, "alternatives": []},
        "modification": None,
        "modification_result": None,
        "tool_results": [{"tool": "search_tourist_places", "status": "ok"}],
    }


def test_planning_query_preserves_selected_currency():
    query = routes_planning._planning_query(
        TripPlanRequest(
            destination="Paris",
            days=3,
            budget=1500,
            currency="EUR",
        )
    )

    entities = extract_entities_from_rules(query)

    assert entities.currency == "EUR"
    assert entities.budget == 1500


def test_planning_routes_require_authentication(planning_env):
    client, _ = planning_env
    assert (
        client.post(
            "/api/planning/plan",
            json={"destination": "Marrakech", "days": 2},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/planning/budget",
            json={"destination": "Marrakech", "days": 2},
        ).status_code
        == 401
    )
    assert client.get("/api/planning/latest").status_code == 401


def test_plan_trip_persists_program_budget_and_history(planning_env, monkeypatch):
    client, factory = planning_env
    headers = _signup(client, "alice@example.com")
    calls: list[dict] = []

    def fake_run_agent(query, *, history=None, **kwargs):
        calls.append({"query": query, "history": history, **kwargs})
        return _fake_state(query)

    monkeypatch.setattr(routes_planning, "run_agent", fake_run_agent)

    response = client.post(
        "/api/planning/plan",
        json={
            "destination": "Marrakech",
            "days": 2,
            "budget": 2000,
            "currency": "MAD",
            "interests": ["Culture"],
            "constraints": ["Sans voiture"],
        },
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["conversation"]["title"] == "Séjour 2 j à Marrakech"
    assert data["program"]["destination"] == "Marrakech"
    assert data["program"]["days"] == 2
    assert data["budget_report"]["budget_status"] == "unverified"
    assert data["budget_validation"]["valid"] is False
    assert data["places"][0]["name"] == "Jardin Majorelle"
    assert data["agent"]["program"]["items"][0]["places"][0]["name"] == "Jardin Majorelle"
    assert data["agent"]["budget_report"]["indicative_status"] == "within_budget"
    assert "budget de 2000 MAD" in calls[0]["query"]
    assert "Culture" in calls[0]["query"]
    assert "Sans voiture" in calls[0]["query"]
    assert calls[0]["history"] == []

    conversation_id = data["conversation"]["id"]
    detail = client.get(f"/api/conversations/{conversation_id}", headers=headers)
    assert detail.status_code == 200
    messages = detail.json()["messages"]
    assert [message["role"] for message in messages] == ["user", "assistant"]
    details = messages[1]["details"]
    assert details["program"]["days"] == 2
    assert details["budget_report"]["currency"] == "MAD"
    assert details["entities"]["destination"] == "Marrakech"

    with session_scope(factory) as session:
        assert session.scalar(select(func.count()).select_from(ConversationRecord)) == 1
        assert (
            session.scalar(select(func.count()).select_from(ConversationMessageRecord))
            == 2
        )
        history_entries = session.scalars(select(UserHistoryRecord)).all()
        assert len(history_entries) == 1
        assert history_entries[0].activity_type == "trip_planning"
        assert history_entries[0].destination == "Marrakech"

    latest = client.get("/api/planning/latest", headers=headers)
    assert latest.status_code == 200
    latest_data = latest.json()
    assert latest_data["found"] is True
    assert latest_data["conversation_id"] == conversation_id
    assert latest_data["program"]["days"] == 2
    assert latest_data["budget_report"]["currency"] == "MAD"
    assert latest_data["places"][0]["name"] == "Jardin Majorelle"


def test_plan_trip_validates_payload(planning_env):
    client, _ = planning_env
    headers = _signup(client, "alice@example.com")

    assert (
        client.post(
            "/api/planning/plan",
            json={"destination": "A", "days": 2},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/planning/plan",
            json={"destination": "Marrakech", "days": 0},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/planning/plan",
            json={"destination": "Marrakech", "days": 2, "budget": -5},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/planning/plan",
            json={"destination": "Marrakech", "days": 2, "currency": "12"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/planning/plan",
            json={"destination": "Marrakech", "days": 2, "currency": "ZZZ"},
            headers=headers,
        ).status_code
        == 422
    )


def test_planning_is_isolated_between_users(planning_env, monkeypatch):
    client, _ = planning_env
    alice = _signup(client, "alice@example.com")
    bob = _signup(client, "bob@example.com")
    monkeypatch.setattr(
        routes_planning,
        "run_agent",
        lambda query, **kwargs: _fake_state(query),
    )

    alice_plan = client.post(
        "/api/planning/plan",
        json={"destination": "Marrakech", "days": 2},
        headers=alice,
    )
    assert alice_plan.status_code == 201
    alice_conversation = alice_plan.json()["conversation"]["id"]

    bob_latest = client.get("/api/planning/latest", headers=bob)
    assert bob_latest.status_code == 200
    assert bob_latest.json()["found"] is False
    assert bob_latest.json()["program"] is None

    assert (
        client.post(
            "/api/planning/plan",
            json={
                "destination": "Marrakech",
                "days": 2,
                "conversation_id": alice_conversation,
            },
            headers=bob,
        ).status_code
        == 404
    )


def test_budget_estimate_returns_structured_report(planning_env, monkeypatch):
    client, _ = planning_env
    headers = _signup(client, "alice@example.com")

    def fake_run_agent(query, **kwargs):
        state = _fake_state(query)
        state["intent"] = Intent.BUDGET
        state["program"] = None
        return state

    monkeypatch.setattr(routes_planning, "run_agent", fake_run_agent)

    invalid = client.post(
        "/api/planning/budget",
        json={
            "destination": "Marrakech",
            "days": 2,
            "budget": 1500,
            "currency": "ZZZ",
        },
        headers=headers,
    )
    assert invalid.status_code == 422

    response = client.post(
        "/api/planning/budget",
        json={
            "destination": "Marrakech",
            "days": 2,
            "budget": 1500,
            "currency": "MAD",
        },
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["budget_report"]["budget"] == 2000.0
    assert data["budget_report"]["indicative_status"] == "within_budget"
    assert data["conversation"]["title"] == "Budget 2 j à Marrakech"
    assert data["agent"]["intent"] == "budget"


def test_planning_error_does_not_leave_orphan_conversation(planning_env, monkeypatch):
    client, factory = planning_env
    headers = _signup(client, "alice@example.com")

    def broken_run_agent(query, **kwargs):
        raise RuntimeError("Agent indisponible")

    monkeypatch.setattr(routes_planning, "run_agent", broken_run_agent)

    response = client.post(
        "/api/planning/plan",
        json={"destination": "Marrakech", "days": 2},
        headers=headers,
    )
    assert response.status_code == 500
    assert response.json()["detail"] == INTERNAL_ERROR_DETAIL
    assert "Agent indisponible" not in response.text
    with session_scope(factory) as session:
        assert session.scalar(select(func.count()).select_from(ConversationRecord)) == 0
        assert (
            session.scalar(select(func.count()).select_from(ConversationMessageRecord))
            == 0
        )


def test_plan_trip_exposes_travel_and_optimization_fields(planning_env, monkeypatch):
    client, _ = planning_env
    headers = _signup(client, "alice@example.com")

    def fake_run_agent(query, **kwargs):
        state = _fake_state(query)
        program = {
            **state["program"],
            "travel_mode": "foot",
            "items": [
                {
                    **state["program"]["items"][0],
                    "travel_legs": [
                        {
                            "from_name": "Jardin Majorelle",
                            "to_name": "Le Jardin",
                            "mode": "foot",
                            "distance_km": 1.2,
                            "duration_minutes": 15.0,
                            "is_estimate": False,
                            "source": "osrm",
                            "source_name": "OSRM (OpenStreetMap, foot)",
                            "source_url": (
                                "https://www.openstreetmap.org/directions"
                                "?engine=fossgis_osrm_foot&route="
                                "31.630000,-8.000000;31.650000,-8.020000"
                            ),
                            "status": "ok",
                        }
                    ],
                    "transport_items": [
                        {
                            "name": "Transport jour 1 (à pied)",
                            "category": "transport",
                            "price": "Gratuit",
                            "price_currency": "MAD",
                            "price_reliability": "free_mode",
                        }
                    ],
                },
                state["program"]["items"][1],
            ],
            "travel_summary": {
                "mode": "foot",
                "leg_count": 1,
                "total_distance_km": 1.2,
                "total_duration_minutes": 15.0,
                "real_route_legs": 1,
                "estimated_legs": 0,
                "sources": [
                    {
                        "name": "OSRM (OpenStreetMap, foot)",
                        "url": (
                            "https://www.openstreetmap.org/directions"
                            "?engine=fossgis_osrm_foot&route="
                            "31.630000,-8.000000;31.650000,-8.020000"
                        ),
                    }
                ],
            },
        }
        report = {
            **state["budget_report"],
            "known_total": 30.0,
            "remaining": 1970.0,
            "missing_price_items": [],
            "unknown_expenses": [],
            "budget_status": "within_budget",
            "breakdown": {
                "lodging": 0.0,
                "food": 30.0,
                "activities": 0.0,
                "transport": 0.0,
                "other": 0.0,
            },
        }
        validation = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "price_traceability": {
                "reliability_level": "medium",
                "official_items": 0,
                "verified_items": 1,
            },
        }
        alternatives = {
            "needed": True,
            "applied": True,
            "changes": [
                {
                    "day": 1,
                    "slot": "restaurant",
                    "action": "replace",
                    "previous": "Le Jardin",
                    "new": "Resto pas cher",
                    "saving": 20.0,
                }
            ],
            "optimized_program": program,
            "before_total": 50.0,
            "after_total": 30.0,
            "estimated_savings": 20.0,
            "currency": "MAD",
            "alternatives": [],
        }
        state.update(
            {
                "program": program,
                "budget_report": report,
                "budget_validation": validation,
                "budget_alternatives": alternatives,
            }
        )
        return state

    monkeypatch.setattr(routes_planning, "run_agent", fake_run_agent)

    response = client.post(
        "/api/planning/plan",
        json={
            "destination": "Marrakech",
            "days": 2,
            "budget": 2000,
            "currency": "MAD",
            "constraints": ["Sans voiture"],
        },
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["program"]["travel_summary"]["mode"] == "foot"
    assert data["program"]["items"][0]["travel_legs"][0]["source"] == "osrm"
    assert data["program"]["items"][0]["transport_items"][0]["category"] == (
        "transport"
    )
    assert data["budget_report"]["breakdown"]["transport"] == 0.0
    assert data["budget_validation"]["price_traceability"]["reliability_level"] == (
        "medium"
    )
    assert data["budget_alternatives"]["applied"] is True
    assert data["budget_alternatives"]["changes"][0]["new"] == "Resto pas cher"
    assert data["agent"]["program"]["travel_summary"]["leg_count"] == 1

    conversation_id = data["conversation"]["id"]
    detail = client.get(f"/api/conversations/{conversation_id}", headers=headers)
    assert detail.status_code == 200
    details = detail.json()["messages"][-1]["details"]
    assert details["program"]["travel_summary"]["leg_count"] == 1
    assert details["budget_alternatives"]["applied"] is True

    latest = client.get("/api/planning/latest", headers=headers)
    assert latest.status_code == 200
    latest_data = latest.json()
    assert latest_data["program"]["travel_summary"]["mode"] == "foot"
    assert latest_data["budget_report"]["breakdown"]["transport"] == 0.0
    assert latest_data["budget_alternatives"]["applied"] is True
