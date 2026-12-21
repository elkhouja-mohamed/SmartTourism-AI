"""Tests de la mise à jour du profil et du changement de mot de passe."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.database.models import UserRecord
from backend.database.session import (
    build_session_factory,
    create_engine_for_url,
    get_db,
    init_db,
    session_scope,
)
from backend.main import app


@pytest.fixture
def profile_env():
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


def _signup(client: TestClient, email: str = "alice@example.com") -> str:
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
    return token


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_profile_update_requires_authentication(profile_env):
    client, _ = profile_env
    assert (
        client.patch("/api/auth/me", json={"first_name": "Bob"}).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/change-password",
            json={
                "current_password": "StrongPass123!",
                "new_password": "NewStrongPass123!",
                "confirm_new_password": "NewStrongPass123!",
            },
        ).status_code
        == 401
    )


def test_profile_update_changes_names_and_email(profile_env):
    client, factory = profile_env
    token = _signup(client)

    response = client.patch(
        "/api/auth/me",
        json={
            "first_name": "  Alicia  ",
            "last_name": "Durand",
            "email": "ALICIA@Example.com",
        },
        headers=_headers(token),
    )
    assert response.status_code == 200
    data = response.json()
    assert data["message"] == "Profil mis à jour."
    assert data["user"]["first_name"] == "Alicia"
    assert data["user"]["last_name"] == "Durand"
    assert data["user"]["email"] == "alicia@example.com"

    me = client.get("/api/auth/me", headers=_headers(token))
    assert me.status_code == 200
    assert me.json()["email"] == "alicia@example.com"

    with session_scope(factory) as session:
        user = session.scalar(
            select(UserRecord).where(UserRecord.id == data["user"]["id"])
        )
        assert user.first_name == "Alicia"
        assert user.email == "alicia@example.com"


def test_profile_update_rejects_duplicate_or_invalid_values(profile_env):
    client, _ = profile_env
    alice_token = _signup(client, "alice@example.com")
    _signup(client, "bob@example.com")

    duplicate = client.patch(
        "/api/auth/me",
        json={"email": "bob@example.com"},
        headers=_headers(alice_token),
    )
    assert duplicate.status_code == 409

    empty = client.patch(
        "/api/auth/me",
        json={"first_name": "   "},
        headers=_headers(alice_token),
    )
    assert empty.status_code == 422

    no_fields = client.patch(
        "/api/auth/me",
        json={},
        headers=_headers(alice_token),
    )
    assert no_fields.status_code == 422

    invalid_email = client.patch(
        "/api/auth/me",
        json={"email": "not-an-email"},
        headers=_headers(alice_token),
    )
    assert invalid_email.status_code == 422


def test_change_password_verifies_current_and_allows_new_login(profile_env):
    client, _ = profile_env
    token = _signup(client)

    wrong = client.post(
        "/api/auth/change-password",
        json={
            "current_password": "WrongPassword1!",
            "new_password": "NewStrongPass123!",
            "confirm_new_password": "NewStrongPass123!",
        },
        headers=_headers(token),
    )
    assert wrong.status_code == 401
    assert "actuel" in wrong.json()["detail"]

    mismatch = client.post(
        "/api/auth/change-password",
        json={
            "current_password": "StrongPass123!",
            "new_password": "NewStrongPass123!",
            "confirm_new_password": "DifferentPass123!",
        },
        headers=_headers(token),
    )
    assert mismatch.status_code == 422

    too_short = client.post(
        "/api/auth/change-password",
        json={
            "current_password": "StrongPass123!",
            "new_password": "short",
            "confirm_new_password": "short",
        },
        headers=_headers(token),
    )
    assert too_short.status_code == 422

    changed = client.post(
        "/api/auth/change-password",
        json={
            "current_password": "StrongPass123!",
            "new_password": "NewStrongPass123!",
            "confirm_new_password": "NewStrongPass123!",
        },
        headers=_headers(token),
    )
    assert changed.status_code == 200
    assert changed.json()["message"] == "Mot de passe mis à jour."

    old_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "StrongPass123!"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "NewStrongPass123!"},
    )
    assert new_login.status_code == 200
