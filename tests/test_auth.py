"""Tests d'authentification, de sessions et d'isolation de l'historique."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from ai_agent.state import Intent
from backend.api import routes_agent, routes_auth
from backend.core.config import Settings
from backend.core.security import hash_password, verify_password
from backend.database.auth_repository import add_history_entry
from backend.database.models import (
    UserHistoryRecord,
    UserRecord,
    UserSessionRecord,
    utc_now,
)
from backend.database.session import (
    build_session_factory,
    create_engine_for_url,
    get_db,
    init_db,
    session_scope,
)
from backend.main import app


@pytest.fixture
def auth_env():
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


def _signup_payload(**overrides) -> dict:
    payload = {
        "first_name": "Alice",
        "last_name": "Martin",
        "email": "alice@example.com",
        "password": "StrongPass123!",
        "confirm_password": "StrongPass123!",
    }
    payload.update(overrides)
    return payload


def _signup(client: TestClient, **overrides):
    return client.post("/api/auth/signup", json=_signup_payload(**overrides))


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_password_hashing_is_salted_and_verifiable():
    first = hash_password("StrongPass123!")
    second = hash_password("StrongPass123!")

    assert first != second
    assert first.startswith("$argon2")
    assert verify_password("StrongPass123!", first) is True
    assert verify_password("StrongPass123!", second) is True
    assert verify_password("MauvaisMotDePasse!", first) is False


def test_signup_creates_user_with_hashed_password_and_session(auth_env):
    client, factory = auth_env

    response = _signup(client)

    assert response.status_code == 201
    data = response.json()
    assert data["user"]["first_name"] == "Alice"
    assert data["user"]["last_name"] == "Martin"
    assert data["user"]["email"] == "alice@example.com"
    assert "password" not in data["user"]
    assert "password_hash" not in data["user"]
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert "smart_tourism_session" in response.cookies

    with session_scope(factory) as session:
        user = session.scalar(
            select(UserRecord).where(UserRecord.email == "alice@example.com")
        )
        assert user is not None
        assert user.password_hash != "StrongPass123!"
        assert user.password_hash.startswith("$argon2")
        assert verify_password("StrongPass123!", user.password_hash)

        sessions = session.scalars(select(UserSessionRecord)).all()
        assert len(sessions) == 1
        assert sessions[0].token_hash != data["access_token"]
        assert len(sessions[0].token_hash) == 64


def test_signup_rejects_duplicate_email_case_insensitive(auth_env):
    client, factory = auth_env
    assert _signup(client).status_code == 201

    duplicate = _signup(client, email="ALICE@Example.com", first_name="Alice2")

    assert duplicate.status_code == 409
    assert "existe déjà" in duplicate.json()["detail"]
    with session_scope(factory) as session:
        assert session.scalar(select(func.count()).select_from(UserRecord)) == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"first_name": "   "},
        {"last_name": ""},
        {"email": "pas-un-email"},
        {"password": "court", "confirm_password": "court"},
        {"confirm_password": "AutreMotDePasse123!"},
    ],
)
def test_signup_validates_input_fields(auth_env, overrides):
    client, _ = auth_env

    response = _signup(client, **overrides)

    assert response.status_code == 422


def test_login_success_and_generic_errors(auth_env):
    client, _ = auth_env
    _signup(client)
    client.cookies.clear()

    response = client.post(
        "/api/auth/login",
        json={"email": "ALICE@example.com", "password": "StrongPass123!"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["user"]["email"] == "alice@example.com"
    assert data["access_token"]

    wrong_password = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "MauvaisPass123!"},
    )
    unknown_email = client.post(
        "/api/auth/login",
        json={"email": "inconnu@example.com", "password": "StrongPass123!"},
    )

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert (
        wrong_password.json()["detail"]
        == unknown_email.json()["detail"]
        == "E-mail ou mot de passe incorrect."
    )


def test_protected_routes_require_valid_session(auth_env):
    client, _ = auth_env

    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/history").status_code == 401
    assert (
        client.get(
            "/api/auth/me", headers=_auth_header("jeton-invalide")
        ).status_code
        == 401
    )


def test_session_accepted_via_cookie_and_bearer(auth_env):
    client, _ = auth_env
    data = _signup(client).json()
    token = data["access_token"]

    # Cookie HttpOnly posé par le backend
    assert client.get("/api/auth/me").json()["email"] == "alice@example.com"

    # En-tête Authorization Bearer
    client.cookies.clear()
    response = client.get("/api/auth/me", headers=_auth_header(token))
    assert response.status_code == 200
    assert response.json()["email"] == "alice@example.com"


def test_logout_revokes_session(auth_env):
    client, factory = auth_env
    data = _signup(client).json()
    token = data["access_token"]

    response = client.post("/api/auth/logout", headers=_auth_header(token))
    assert response.status_code == 200
    assert "déconnecté" in response.json()["message"].lower()

    client.cookies.clear()
    assert (
        client.get("/api/auth/me", headers=_auth_header(token)).status_code == 401
    )
    with session_scope(factory) as session:
        assert session.scalars(select(UserSessionRecord)).all() == []


def test_expired_session_is_rejected(auth_env):
    client, factory = auth_env
    token = _signup(client).json()["access_token"]

    with session_scope(factory) as session:
        record = session.scalar(select(UserSessionRecord))
        record.expires_at = utc_now() - timedelta(minutes=1)

    client.cookies.clear()
    assert (
        client.get("/api/auth/me", headers=_auth_header(token)).status_code == 401
    )


def test_history_is_strictly_isolated_between_users(auth_env):
    client, factory = auth_env
    alice_token = _signup(client).json()["access_token"]
    bob_token = _signup(
        client,
        first_name="Bob",
        last_name="Durand",
        email="bob@example.com",
    ).json()["access_token"]
    client.cookies.clear()

    with session_scope(factory) as session:
        alice = session.scalar(
            select(UserRecord).where(UserRecord.email == "alice@example.com")
        )
        bob = session.scalar(
            select(UserRecord).where(UserRecord.email == "bob@example.com")
        )
        alice_trip = add_history_entry(
            session,
            user_id=alice.id,
            activity_type="trip_planning",
            request="Planifie 2 jours à Marrakech",
            response="Jour 1 : Jardin Majorelle",
            destination="Marrakech",
        )
        alice_food = add_history_entry(
            session,
            user_id=alice.id,
            activity_type="restaurants",
            request="Où manger à Marrakech ?",
            response="Chez Ali",
            destination="Marrakech",
        )
        bob_entry = add_history_entry(
            session,
            user_id=bob.id,
            activity_type="budget",
            request="Budget pour Paris",
            response="Estimation pour Bob",
            destination="Paris",
        )
        alice_id, bob_id = alice.id, bob.id
        alice_trip_id, alice_food_id = alice_trip.id, alice_food.id
        bob_entry_id = bob_entry.id

    alice_headers = _auth_header(alice_token)
    bob_headers = _auth_header(bob_token)

    alice_history = client.get("/api/history", headers=alice_headers).json()
    assert {item["id"] for item in alice_history} == {
        alice_trip_id,
        alice_food_id,
    }
    assert all(item["response"] != "Estimation pour Bob" for item in alice_history)

    bob_history = client.get("/api/history", headers=bob_headers).json()
    assert [item["id"] for item in bob_history] == [bob_entry_id]

    # Un user_id forgé dans la requête ne change rien : l'identité vient du jeton.
    forged = client.get(
        f"/api/history?user_id={alice_id}", headers=bob_headers
    ).json()
    assert [item["id"] for item in forged] == [bob_entry_id]

    # Accès direct ou suppression d'une entrée d'un autre utilisateur : 404.
    assert (
        client.get(
            f"/api/history/{alice_trip_id}", headers=bob_headers
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/history/{alice_trip_id}", headers=bob_headers
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/history/{bob_entry_id}", headers=alice_headers
        ).status_code
        == 404
    )

    # L'utilisateur peut consulter et supprimer ses propres entrées.
    assert (
        client.get(
            f"/api/history/{alice_trip_id}", headers=alice_headers
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/api/history/{alice_trip_id}", headers=alice_headers
        ).status_code
        == 204
    )
    remaining_ids = {
        item["id"]
        for item in client.get("/api/history", headers=alice_headers).json()
    }
    assert remaining_ids == {alice_food_id}
    assert bob_id != alice_id


def test_authenticated_agent_ask_saves_history(auth_env, monkeypatch):
    client, factory = auth_env
    token = _signup(client).json()["access_token"]
    client.cookies.clear()

    def fake_run_agent(query):
        return {
            "query": query,
            "language": "fr",
            "intent": Intent.TRIP_PLANNING,
            "confidence": 0.95,
            "analysis_source": "rules",
            "entities": {"destination": "Marrakech", "duration_days": 3},
            "places": [],
            "response": "Jour 1 : Jardin Majorelle",
            "steps": ["Étape 1"],
        }

    monkeypatch.setattr(routes_agent, "run_agent", fake_run_agent)

    response = client.post(
        "/api/agent/ask",
        json={"query": "Planifie 3 jours à Marrakech"},
        headers=_auth_header(token),
    )

    assert response.status_code == 200
    history = client.get("/api/history", headers=_auth_header(token)).json()
    assert len(history) == 1
    item = history[0]
    assert item["activity_type"] == "trip_planning"
    assert item["destination"] == "Marrakech"
    assert item["request"] == "Planifie 3 jours à Marrakech"
    assert item["response"] == "Jour 1 : Jardin Majorelle"

    with session_scope(factory) as session:
        entry = session.scalar(select(UserHistoryRecord))
        user = session.scalar(select(UserRecord))
        assert entry.user_id == user.id


def test_authenticated_agent_ask_accepts_persistent_conversation(auth_env, monkeypatch):
    client, _factory = auth_env
    token = _signup(client).json()["access_token"]
    conversation_id = client.post(
        "/api/conversations",
        headers=_auth_header(token),
    ).json()["id"]

    calls: list[dict] = []

    def fake_run_agent(query, **kwargs):
        calls.append({"query": query, **kwargs})
        return {
            "query": query,
            "language": "fr",
            "intent": Intent.TOURISM_SEARCH,
            "confidence": 0.9,
            "analysis_source": "rules",
            "entities": {"destination": "Marrakech"},
            "places": [],
            "response": "Voici quelques lieux à Marrakech.",
            "steps": ["Recherche terminée"],
        }

    monkeypatch.setattr(routes_agent, "run_agent", fake_run_agent)

    response = client.post(
        "/api/agent/ask",
        json={"query": "Que visiter ?", "conversation_id": conversation_id},
        headers=_auth_header(token),
    )

    assert response.status_code == 200
    assert calls[0]["conversation_id"] == conversation_id
    assert calls[0]["thread_id"].endswith(f":conversation:{conversation_id}")

    detail = client.get(
        f"/api/conversations/{conversation_id}",
        headers=_auth_header(token),
    ).json()
    assert [message["role"] for message in detail["messages"]] == [
        "user",
        "assistant",
    ]


def test_anonymous_agent_ask_does_not_save_history(auth_env, monkeypatch):
    client, factory = auth_env

    def fake_run_agent(query):
        return {
            "query": query,
            "language": "fr",
            "intent": Intent.GENERAL,
            "confidence": 0.4,
            "analysis_source": "rules",
            "entities": {},
            "places": [],
            "response": "Bonjour",
            "steps": [],
        }

    monkeypatch.setattr(routes_agent, "run_agent", fake_run_agent)

    response = client.post("/api/agent/ask", json={"query": "Bonjour"})

    assert response.status_code == 200
    with session_scope(factory) as session:
        assert (
            session.scalar(select(func.count()).select_from(UserHistoryRecord))
            == 0
        )


def test_session_cookie_is_secure_in_production(auth_env, monkeypatch):
    client, _ = auth_env
    production = Settings(
        app_env="production",
        auth_cookie_secure=False,
        auth_cookie_name="smart_tourism_session",
        auth_session_duration_hours=24,
    )
    monkeypatch.setattr(routes_auth, "get_settings", lambda: production)

    response = _signup(client, email="prod@example.com")
    assert response.status_code == 201
    set_cookie = response.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie
    assert "Secure" in set_cookie
    assert "SameSite=lax" in set_cookie

    logout = client.post(
        "/api/auth/logout",
        headers=_auth_header(response.json()["access_token"]),
    )
    assert logout.status_code == 200
    assert "Secure" in logout.headers.get("set-cookie", "")
