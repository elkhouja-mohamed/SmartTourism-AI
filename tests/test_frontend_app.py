"""Tests de non-régression de l'interface Streamlit."""

from pathlib import Path
from unittest.mock import patch

import pytest
import requests
from streamlit.testing.v1 import AppTest

from frontend import api_client

APP_PATH = str(Path(__file__).resolve().parents[1] / "frontend" / "app.py")
USER = {
    "id": 1,
    "first_name": "Alice",
    "last_name": "Martin",
    "email": "alice@example.com",
}


def _run_authenticated_app():
    app = AppTest.from_file(APP_PATH)
    app.session_state["auth_token"] = "fake-token"
    app.run(timeout=20)
    return app


@pytest.mark.parametrize(
    "network_error",
    [
        requests.ConnectionError(
            "HTTPConnectionPool(host='localhost', port=8000): "
            "Max retries exceeded with url: /api/auth/login"
        ),
        requests.Timeout("Read timed out"),
    ],
)
def test_api_connection_error_shows_clear_message(network_error):
    with (
        patch("frontend.api_client.requests.request", side_effect=network_error),
        pytest.raises(api_client.ApiError) as error,
    ):
        api_client.login("alice@example.com", "secret")

    assert error.value.message == "Aucune connexion disponible"
    assert str(error.value) == "Aucune connexion disponible"
    assert "HTTPConnectionPool" not in error.value.message
    assert "localhost" not in error.value.message


def test_logout_does_not_fail_on_instantiated_nav_widget():
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch("frontend.api_client.logout", return_value={"message": "ok"}),
        patch("frontend.api_client.get_history", return_value=[]),
        patch("frontend.api_client.get_conversations", return_value=[]),
    ):
        at = _run_authenticated_app()
        assert not at.exception

        at.radio(key="nav").set_value("espace").run(timeout=20)
        assert not at.exception

        logout_button = next(
            button for button in at.button if button.label == "Se déconnecter"
        )
        logout_button.click().run(timeout=20)

        assert not at.exception
        assert at.session_state.get("auth_token") is None


def test_chat_creates_conversation_and_renders_structured_response():
    state = {"conversation": None, "messages": []}

    def fake_create(token, title=None):
        state["conversation"] = {
            "id": 1,
            "title": "Nouvelle conversation",
            "created_at": "2026-12-21T10:00:00",
            "updated_at": "2026-12-21T10:00:00",
        }
        return state["conversation"]

    def fake_send(token, conversation_id, content):
        state["conversation"]["title"] = content[:60]
        user_message = {
            "id": 1,
            "role": "user",
            "content": content,
            "details": None,
            "created_at": "2026-12-21T10:00:00",
        }
        assistant_message = {
            "id": 2,
            "role": "assistant",
            "content": "Voici des lieux à visiter à Marrakech.",
            "details": {
                "intent": "tourism_search",
                "confidence": 0.9,
                "places": [
                    {
                        "name": "Jardin Majorelle",
                        "category": "attraction",
                    }
                ],
                "steps": ["Recherche OpenStreetMap"],
            },
            "created_at": "2026-12-21T10:00:01",
        }
        state["messages"] = [user_message, assistant_message]
        return {
            "conversation": state["conversation"],
            "user_message": user_message,
            "assistant_message": assistant_message,
            "agent": {
                "query": content,
                "language": "fr",
                "intent": "tourism_search",
                "confidence": 0.9,
                "analysis_source": "rules",
                "entities": {"destination": "Marrakech"},
                "places": assistant_message["details"]["places"],
                "response": assistant_message["content"],
                "steps": assistant_message["details"]["steps"],
            },
        }

    def fake_get_conversation(token, conversation_id):
        return {**state["conversation"], "messages": state["messages"]}

    def fake_get_conversations(token, limit=100):
        return [state["conversation"]] if state["conversation"] else []

    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_conversations",
            side_effect=fake_get_conversations,
        ),
        patch(
            "frontend.api_client.create_conversation",
            side_effect=fake_create,
        ),
        patch(
            "frontend.api_client.send_conversation_message",
            side_effect=fake_send,
        ),
        patch(
            "frontend.api_client.get_conversation",
            side_effect=fake_get_conversation,
        ),
    ):
        at = _run_authenticated_app()
        assert not at.exception
        assert len(at.pills) == 1
        assert len(at.chat_input) == 1

        at.chat_input[0].set_value("Que visiter à Marrakech ?").run(timeout=20)
        assert not at.exception
        assert at.session_state.get("conversation_id") == 1
        markdown_values = [item.value for item in at.markdown]
        assert "Voici des lieux à visiter à Marrakech." in markdown_values
        assert any("Jardin Majorelle" in value for value in markdown_values)
        assert any(
            button.label == "**Que visiter à Marrakech ?**"
            for button in at.button
        )


def test_chat_reports_agent_error_and_offers_retry():
    def fake_send_error(*args, **kwargs):
        raise api_client.ApiError("Service indisponible", status_code=500)

    with (
        patch("frontend.api_client.me", return_value=USER),
        patch("frontend.api_client.get_conversations", return_value=[]),
        patch(
            "frontend.api_client.create_conversation",
            return_value={
                "id": 3,
                "title": "Nouvelle conversation",
                "created_at": "2026-12-21T10:00:00",
                "updated_at": "2026-12-21T10:00:00",
            },
        ),
        patch(
            "frontend.api_client.send_conversation_message",
            side_effect=fake_send_error,
        ),
        patch("frontend.api_client.delete_conversation") as delete_mock,
    ):
        at = _run_authenticated_app()
        at.chat_input[0].set_value("Que visiter à Marrakech ?").run(timeout=20)

        assert not at.exception
        assert at.error
        assert "Service indisponible" in at.error[0].value
        assert at.session_state.get("conversation_id") is None
        assert at.session_state.get("retry_prompt") == "Que visiter à Marrakech ?"
        assert any(button.label == "Réessayer" for button in at.button)
        delete_mock.assert_called_once_with("fake-token", 3)


def test_conversation_suggestion_and_sidebar_actions():
    state = {"conversation": None, "messages": []}

    def fake_create(token, title=None):
        state["conversation"] = {
            "id": 5,
            "title": "Nouvelle conversation",
            "created_at": "2026-12-21T10:00:00",
            "updated_at": "2026-12-21T10:00:00",
        }
        return state["conversation"]

    def fake_send(token, conversation_id, content):
        state["conversation"]["title"] = content[:60]
        user_message = {
            "id": 10,
            "role": "user",
            "content": content,
            "details": None,
            "created_at": "2026-12-21T10:00:00",
        }
        assistant_message = {
            "id": 11,
            "role": "assistant",
            "content": "Réponse de test.",
            "details": {},
            "created_at": "2026-12-21T10:00:01",
        }
        state["messages"] = [user_message, assistant_message]
        return {
            "conversation": state["conversation"],
            "user_message": user_message,
            "assistant_message": assistant_message,
            "agent": {
                "query": content,
                "language": "fr",
                "intent": "tourism_search",
                "confidence": 0.8,
                "analysis_source": "rules",
                "entities": {},
                "places": [],
                "response": "Réponse de test.",
                "steps": [],
            },
        }

    def fake_get_conversation(token, conversation_id):
        return {**state["conversation"], "messages": state["messages"]}

    def fake_get_conversations(token, limit=100):
        return [state["conversation"]] if state["conversation"] else []

    def fake_delete(token, conversation_id):
        state["conversation"] = None
        state["messages"] = []

    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_conversations",
            side_effect=fake_get_conversations,
        ),
        patch(
            "frontend.api_client.create_conversation",
            side_effect=fake_create,
        ),
        patch(
            "frontend.api_client.send_conversation_message",
            side_effect=fake_send,
        ),
        patch(
            "frontend.api_client.get_conversation",
            side_effect=fake_get_conversation,
        ),
        patch(
            "frontend.api_client.delete_conversation",
            side_effect=fake_delete,
        ),
    ):
        at = _run_authenticated_app()
        at.pills[0].set_value("Que visiter à Marrakech ?").run(timeout=20)
        assert not at.exception
        assert at.session_state.get("conversation_id") == 5

        at.button(key="open_conversation_5").click().run(timeout=20)
        assert at.session_state.get("conversation_id") == 5

        at.button(key="delete_conversation_5").click().run(timeout=20)
        assert not at.exception
        assert state["conversation"] is None
        assert at.session_state.get("conversation_id") is None
