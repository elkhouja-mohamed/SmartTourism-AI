"""Tests des conversations personnelles, de leur persistance et de leur isolation."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from ai_agent.graph import get_thread_state
from ai_agent.memory import conversation_thread_id
from ai_agent.state import Intent
from backend.api import routes_conversations
from backend.core.errors import INTERNAL_ERROR_DETAIL
from backend.database.conversation_repository import add_message, get_conversation
from backend.database.models import (
    AgentCheckpointRecord,
    ConversationMessageRecord,
    ConversationRecord,
    UserHistoryRecord,
    UserRecord,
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
def conversation_env():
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


def _signup(client: TestClient, email: str) -> str:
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


def _fake_agent_state(query: str) -> dict:
    return {
        "query": query,
        "language": "fr",
        "intent": Intent.TOURISM_SEARCH,
        "confidence": 0.92,
        "analysis_source": "rules",
        "entities": {"destination": "Marrakech"},
        "places": [
            {
                "name": "Jardin Majorelle",
                "category": "attraction",
                "latitude": 31.641,
                "longitude": -8.003,
            }
        ],
        "response": "Voici quelques lieux à visiter à Marrakech.",
        "steps": ["Recherche OpenStreetMap: 1 lieu(x) à Marrakech"],
    }


def test_conversation_routes_require_authentication(conversation_env):
    client, _ = conversation_env

    assert client.get("/api/conversations").status_code == 401
    assert client.post("/api/conversations").status_code == 401
    assert client.get("/api/conversations/1").status_code == 401
    assert client.delete("/api/conversations/1").status_code == 401
    assert (
        client.post(
            "/api/conversations/1/messages",
            json={"content": "Bonjour"},
        ).status_code
        == 401
    )


def test_conversations_are_isolated_between_users(conversation_env):
    client, _ = conversation_env
    alice = _headers(_signup(client, "alice@example.com"))
    bob = _headers(_signup(client, "bob@example.com"))

    created = client.post("/api/conversations", headers=alice)
    assert created.status_code == 201
    conversation = created.json()
    assert conversation["title"] == "Nouvelle conversation"
    assert conversation["messages"] == []
    conversation_id = conversation["id"]

    assert [
        item["id"]
        for item in client.get("/api/conversations", headers=alice).json()
    ] == [conversation_id]
    assert client.get("/api/conversations", headers=bob).json() == []

    assert (
        client.get(
            f"/api/conversations/{conversation_id}",
            headers=bob,
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/conversations/{conversation_id}",
            headers=bob,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/conversations/{conversation_id}/messages",
            json={"content": "Bonjour"},
            headers=bob,
        ).status_code
        == 404
    )

    assert (
        client.get(
            f"/api/conversations/{conversation_id}",
            headers=alice,
        ).status_code
        == 200
    )


def test_sending_messages_saves_history_and_conversation_context(
    conversation_env,
    monkeypatch,
):
    client, factory = conversation_env
    alice = _headers(_signup(client, "alice@example.com"))
    conversation_id = client.post(
        "/api/conversations",
        headers=alice,
    ).json()["id"]

    calls: list[dict] = []

    def fake_run_agent(query, *, history=None, **kwargs):
        calls.append({"query": query, "history": history, **kwargs})
        return _fake_agent_state(query)

    monkeypatch.setattr(routes_conversations, "run_agent", fake_run_agent)

    first = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"content": "Planifie 3 jours à Marrakech"},
        headers=alice,
    )
    assert first.status_code == 201
    first_data = first.json()
    assert first_data["conversation"]["title"] == "Planifie 3 jours à Marrakech"
    assert first_data["user_message"]["role"] == "user"
    assert first_data["assistant_message"]["role"] == "assistant"
    assert (
        first_data["assistant_message"]["content"]
        == "Voici quelques lieux à visiter à Marrakech."
    )
    details = first_data["assistant_message"]["details"]
    assert details["intent"] == "tourism_search"
    assert details["places"][0]["name"] == "Jardin Majorelle"
    assert details["steps"] == ["Recherche OpenStreetMap: 1 lieu(x) à Marrakech"]
    assert first_data["agent"]["intent"] == "tourism_search"
    assert calls[0]["history"] == []

    second = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"content": "Et où manger ?"},
        headers=alice,
    )
    assert second.status_code == 201
    assert second.json()["conversation"]["title"] == "Planifie 3 jours à Marrakech"
    assert [item["role"] for item in calls[1]["history"]] == ["user", "assistant"]
    assert calls[1]["history"][0]["content"] == "Planifie 3 jours à Marrakech"
    assert (
        calls[1]["history"][1]["content"]
        == "Voici quelques lieux à visiter à Marrakech."
    )

    detail = client.get(
        f"/api/conversations/{conversation_id}",
        headers=alice,
    )
    assert detail.status_code == 200
    messages = detail.json()["messages"]
    assert [message["role"] for message in messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert messages[1]["details"]["places"][0]["name"] == "Jardin Majorelle"

    with session_scope(factory) as session:
        user = session.scalar(
            select(UserRecord).where(UserRecord.email == "alice@example.com")
        )
        conversation = session.get(ConversationRecord, conversation_id)
        assert conversation.user_id == user.id
        assert (
            session.scalar(select(func.count()).select_from(ConversationMessageRecord))
            == 4
        )
        history_entries = session.scalars(
            select(UserHistoryRecord).where(UserHistoryRecord.user_id == user.id)
        ).all()
        assert len(history_entries) == 2
        assert history_entries[0].request == "Planifie 3 jours à Marrakech"
        assert history_entries[0].destination == "Marrakech"


def test_agent_error_does_not_persist_orphan_messages(
    conversation_env,
    monkeypatch,
):
    client, factory = conversation_env
    alice = _headers(_signup(client, "alice@example.com"))
    conversation_id = client.post(
        "/api/conversations",
        headers=alice,
    ).json()["id"]

    def broken_run_agent(query, *, history=None, **kwargs):
        raise RuntimeError("Agent indisponible")

    monkeypatch.setattr(routes_conversations, "run_agent", broken_run_agent)

    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"content": "Que visiter à Marrakech ?"},
        headers=alice,
    )
    assert response.status_code == 500
    assert response.json()["detail"] == INTERNAL_ERROR_DETAIL
    assert "Agent indisponible" not in response.text

    detail = client.get(
        f"/api/conversations/{conversation_id}",
        headers=alice,
    )
    assert detail.status_code == 200
    assert detail.json()["messages"] == []
    with session_scope(factory) as session:
        assert (
            session.scalar(select(func.count()).select_from(ConversationMessageRecord))
            == 0
        )
        assert (
            session.scalar(select(func.count()).select_from(UserHistoryRecord))
            == 0
        )


def test_empty_agent_response_uses_non_empty_fallback(
    conversation_env,
    monkeypatch,
):
    client, _ = conversation_env
    alice = _headers(_signup(client, "alice@example.com"))
    conversation_id = client.post(
        "/api/conversations",
        headers=alice,
    ).json()["id"]

    monkeypatch.setattr(
        routes_conversations,
        "run_agent",
        lambda query, *, history=None, **kwargs: {
            **_fake_agent_state(query),
            "response": "   ",
        },
    )

    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"content": "Bonjour"},
        headers=alice,
    )
    assert response.status_code == 201
    assert response.json()["assistant_message"]["content"].strip()
    assert "reformuler" in response.json()["assistant_message"]["content"]
    assert (
        response.json()["agent"]["response"]
        == response.json()["assistant_message"]["content"]
    )


def test_message_validation_and_conversation_deletion(conversation_env):
    client, factory = conversation_env
    alice = _headers(_signup(client, "alice@example.com"))
    conversation_id = client.post(
        "/api/conversations",
        headers=alice,
    ).json()["id"]

    invalid = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"content": "   "},
        headers=alice,
    )
    assert invalid.status_code == 422

    with session_scope(factory) as session:
        user = session.scalar(select(UserRecord))
        conversation = get_conversation(
            session,
            user_id=user.id,
            conversation_id=conversation_id,
        )
        add_message(session, conversation, role="user", content="Message de test")
        add_message(
            session,
            conversation,
            role="assistant",
            content="Réponse de test",
        )

    deleted = client.delete(
        f"/api/conversations/{conversation_id}",
        headers=alice,
    )
    assert deleted.status_code == 204
    assert (
        client.get(
            f"/api/conversations/{conversation_id}",
            headers=alice,
        ).status_code
        == 404
    )
    with session_scope(factory) as session:
        assert (
            session.scalar(select(func.count()).select_from(ConversationRecord))
            == 0
        )
        assert (
            session.scalar(select(func.count()).select_from(ConversationMessageRecord))
            == 0
        )


def test_conversation_messages_use_persistent_thread_memory(
    conversation_env,
    monkeypatch,
    fake_tools,
):
    client, factory = conversation_env
    alice_token = _signup(client, "alice@example.com")
    bob_token = _signup(client, "bob@example.com")
    alice = _headers(alice_token)
    bob = _headers(bob_token)

    alice_conversation = client.post("/api/conversations", headers=alice).json()["id"]
    bob_conversation = client.post("/api/conversations", headers=bob).json()["id"]

    from ai_agent.graph import run_agent as real_run_agent

    def offline_run_agent(query, **kwargs):
        kwargs["use_llm"] = False
        return real_run_agent(query, **kwargs)

    monkeypatch.setattr(routes_conversations, "run_agent", offline_run_agent)

    planning = client.post(
        f"/api/conversations/{alice_conversation}/messages",
        json={
            "content": (
                "Organise-moi un séjour de 3 jours à Marrakech avec un budget "
                "de 2 000 DH."
            )
        },
        headers=alice,
    )
    assert planning.status_code == 201
    planning_data = planning.json()
    assert planning_data["agent"]["intent"] == "trip_planning"
    assert "Planification" in planning_data["assistant_message"]["content"]
    assert "Jour 1" not in planning_data["assistant_message"]["content"]

    with session_scope(factory) as session:
        alice_id = session.scalar(
            select(UserRecord.id).where(UserRecord.email == "alice@example.com")
        )
        bob_id = session.scalar(
            select(UserRecord.id).where(UserRecord.email == "bob@example.com")
        )
    alice_thread = conversation_thread_id(alice_id, alice_conversation)
    bob_thread = conversation_thread_id(bob_id, bob_conversation)
    assert planning_data["assistant_message"]["details"]["thread_id"] == alice_thread

    modification = client.post(
        f"/api/conversations/{alice_conversation}/messages",
        json={"content": "Remplace le restaurant du deuxième jour"},
        headers=alice,
    )
    assert modification.status_code == 201
    modification_data = modification.json()
    assert (
        "J'ai remplacé le restaurant du jour 2"
        in modification_data["assistant_message"]["content"]
    )
    assert any(
        "modification replace restaurant jour 2" in step
        for step in modification_data["agent"]["steps"]
    )

    # Bob ne peut pas accéder à la conversation d'Alice ni à sa mémoire.
    assert (
        client.post(
            f"/api/conversations/{alice_conversation}/messages",
            json={"content": "Remplace le restaurant du deuxième jour"},
            headers=bob,
        ).status_code
        == 404
    )
    bob_reply = client.post(
        f"/api/conversations/{bob_conversation}/messages",
        json={"content": "Remplace le restaurant du deuxième jour"},
        headers=bob,
    )
    assert bob_reply.status_code == 201
    assert (
        "pas encore de programme"
        in bob_reply.json()["assistant_message"]["content"]
    )

    from ai_agent.memory import get_checkpointer_for_bind

    with session_scope(factory) as session:
        checkpointer = get_checkpointer_for_bind(session.get_bind())
        alice_state = get_thread_state(
            thread_id=alice_thread,
            checkpointer=checkpointer,
        )
        bob_state = get_thread_state(
            thread_id=bob_thread,
            checkpointer=checkpointer,
        )
    assert alice_state is not None and alice_state.get("program") is not None
    assert bob_state is not None and bob_state.get("program") is None

    # La suppression de la conversation efface aussi ses checkpoints.
    deleted = client.delete(
        f"/api/conversations/{alice_conversation}",
        headers=alice,
    )
    assert deleted.status_code == 204
    with session_scope(factory) as session:
        assert (
            session.scalars(
                select(AgentCheckpointRecord).where(
                    AgentCheckpointRecord.thread_id == alice_thread
                )
            ).all()
            == []
        )
