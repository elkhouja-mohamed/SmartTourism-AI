"""Tests de non-régression de l'interface Streamlit."""

from pathlib import Path
from unittest.mock import patch

import pytest
import requests
from streamlit.testing.v1 import AppTest

from frontend import api_client
from frontend.views.agent_chat import (
    _collect_sources,
    _source_card_html,
    _split_inline_sources,
)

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
        assert any(
            "resp-paragraph" in value
            and "Voici des lieux à visiter à Marrakech." in value
            for value in markdown_values
        )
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


def test_split_inline_sources_extracts_only_trailing_link_block():
    body, links = _split_inline_sources(
        "Réponse de l'agent.\n\nSources :\n"
        "- [OpenStreetMap — Jardin Majorelle](https://www.openstreetmap.org/node/1)\n"
        "- [OpenStreetMap — Palais Bahia](https://www.openstreetmap.org/node/2)"
    )
    assert body == "Réponse de l'agent."
    assert links == [
        {
            "label": "OpenStreetMap — Jardin Majorelle",
            "url": "https://www.openstreetmap.org/node/1",
        },
        {
            "label": "OpenStreetMap — Palais Bahia",
            "url": "https://www.openstreetmap.org/node/2",
        },
    ]

    untouched, no_links = _split_inline_sources(
        "Texte.\n\nSources :\n- pas un lien Markdown"
    )
    assert untouched == "Texte.\n\nSources :\n- pas un lien Markdown"
    assert no_links == []

    plain, none = _split_inline_sources("Aucune source ici.")
    assert plain == "Aucune source ici."
    assert none == []


def test_collect_sources_deduplicates_and_ignores_unsafe_urls():
    details = {
        "places": [
            {
                "name": "Jardin Majorelle",
                "source_url": "https://www.openstreetmap.org/node/1",
                "website": "javascript:alert(1)",
            }
        ]
    }
    inline = [
        {
            "label": "OpenStreetMap — Jardin Majorelle",
            "url": "https://www.openstreetmap.org/node/1",
        },
        {"label": "Autre source", "url": "https://example.com/source"},
        {"label": "Lien dangereux", "url": "javascript:alert(1)"},
    ]

    sources = _collect_sources(details, inline)

    assert [source.get("name") for source in sources] == [
        "Jardin Majorelle",
        "Autre source",
    ]
    assert sources[1]["external"] is True


def test_source_card_escapes_html_and_rejects_unsafe_links():
    card = _source_card_html(
        1,
        {
            "name": "<script>alert(1)</script>",
            "category": "attraction",
            "source_url": "javascript:alert(1)",
            "website": "data:text/html,<script>alert(1)</script>",
        },
    )

    assert "<script>" not in card
    assert "&lt;script&gt;" in card
    assert "javascript:" not in card
    assert "data:text/html" not in card


def test_agent_sources_are_hidden_in_popover_and_inline_block_removed():
    conversation = {
        "id": 7,
        "title": "Lieux à Marrakech",
        "created_at": "2026-12-21T10:00:00",
        "updated_at": "2026-12-21T10:00:00",
    }
    messages = [
        {
            "id": 1,
            "role": "user",
            "content": "Que visiter à Marrakech ?",
            "details": None,
            "created_at": "2026-12-21T10:00:00",
        },
        {
            "id": 2,
            "role": "assistant",
            "content": (
                "Voici trois lieux incontournables.\n\nSources :\n"
                "- [OpenStreetMap (Nominatim) — Jardin Majorelle]"
                "(https://www.openstreetmap.org/node/1)"
            ),
            "details": {
                "intent": "tourism_search",
                "confidence": 0.9,
                "analysis_source": "rules",
                "entities": {
                    "destination": "Marrakech",
                    "duration_days": 3,
                    "budget": 2000,
                    "currency": "MAD",
                },
                "places": [
                    {
                        "name": "Jardin Majorelle",
                        "category": "attraction",
                        "address": "Rue Yves Saint Laurent",
                        "city": "Marrakech",
                        "website": "https://jardinmajorelle.com",
                        "source_name": "OpenStreetMap (Nominatim)",
                        "source_url": "https://www.openstreetmap.org/node/1",
                        "latitude": 31.6415,
                        "longitude": -8.0015,
                    }
                ],
                "steps": ["Recherche OpenStreetMap", "Réponse formulée"],
            },
            "created_at": "2026-12-21T10:00:01",
        },
    ]

    app = AppTest.from_file(APP_PATH)
    app.session_state["auth_token"] = "fake-token"
    app.session_state["conversation_id"] = conversation["id"]
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_conversations",
            return_value=[conversation],
        ),
        patch(
            "frontend.api_client.get_conversation",
            return_value={**conversation, "messages": messages},
        ),
    ):
        app.run(timeout=20)

    assert not app.exception
    markdown_values = [item.value for item in app.markdown]
    assert any(
        "resp-paragraph" in value
        and "Voici trois lieux incontournables." in value
        for value in markdown_values
    )
    assert not any("Sources :" in value for value in markdown_values)
    assert any(
        "agent-response-header" in value and "Assistant IA" in value
        for value in markdown_values
    )
    assert not any(
        any(hidden in value for hidden in ("Recherche de lieux", "Confiance", "Analyse par règles"))
        for value in markdown_values
    )

    popovers = app.get("popover")
    assert len(popovers) == 2
    assert all(popover.proto.popover.open is False for popover in popovers)

    sources_popover = next(
        popover
        for popover in popovers
        if popover.proto.popover.label.startswith("Sources (")
    )
    assert sources_popover.proto.popover.label == "Sources (1)"
    sources_markdown = [item.value for item in sources_popover.markdown]
    assert any("Jardin Majorelle" in value for value in sources_markdown)
    assert any("Rue Yves Saint Laurent" in value for value in sources_markdown)
    assert any("jardinmajorelle.com" in value for value in sources_markdown)
    assert any("openstreetmap.org" in value for value in sources_markdown)

    details_popover = next(
        popover for popover in popovers if popover.proto.popover.label == "Détails"
    )
    details_markdown = [item.value for item in details_popover.markdown]
    assert any("Recherche OpenStreetMap" in value for value in details_markdown)
    assert any("Marrakech" in value for value in details_markdown)
    assert not any(
        any(hidden in value for hidden in ("Recherche de lieux", "Confiance", "Analyse par règles"))
        for value in details_markdown
    )


def test_planning_answer_links_to_plan_without_repeating_itinerary():
    conversation = {
        "id": 17,
        "title": "Séjour à Marrakech",
        "created_at": "2026-12-21T10:00:00",
        "updated_at": "2026-12-21T10:00:00",
    }
    program = {
        "destination": "Marrakech",
        "days": 2,
        "items": [
            {"day": 1, "places": [{"name": "Jardin Majorelle"}]},
            {"day": 2, "places": [{"name": "Palais Bahia"}]},
        ],
    }
    messages = [
        {
            "id": 1,
            "role": "user",
            "content": "Planifie 2 jours à Marrakech",
            "details": None,
            "created_at": "2026-12-21T10:00:00",
        },
        {
            "id": 2,
            "role": "assistant",
            "content": (
                "Votre séjour de 2 jours à Marrakech est prêt. Retrouvez "
                "l’itinéraire détaillé dans Planification."
            ),
            "details": {
                "intent": "trip_planning",
                "program": program,
                "places": [{"name": "Jardin Majorelle"}],
                "budget_report": {"currency": "MAD"},
                "entities": {"destination": "Marrakech"},
            },
            "created_at": "2026-12-21T10:00:01",
        },
    ]
    app = AppTest.from_file(APP_PATH)
    app.session_state["auth_token"] = "fake-token"
    app.session_state["conversation_id"] = conversation["id"]
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch("frontend.api_client.get_conversations", return_value=[conversation]),
        patch(
            "frontend.api_client.get_conversation",
            return_value={**conversation, "messages": messages},
        ),
        patch(
            "frontend.api_client.get_latest_plan",
            side_effect=AssertionError("The message plan should be used directly"),
        ),
    ):
        app.run(timeout=20)
        assert not app.exception
        markdown_values = [item.value for item in app.markdown]
        assert any(
            "Planification" in value
            and "resp-paragraph" in value
            for value in markdown_values
        )
        assert not any(
            "chat-place-content" in value and "Jardin Majorelle" in value
            for value in markdown_values
        )
        assert not any(
            expander.label in {
                "Carte interactive",
                "Itinéraire jour par jour",
                "Budget du séjour",
            }
            for expander in app.expander
        )

        next(
            button for button in app.button
            if button.label == "Ouvrir Planification"
        ).click().run(timeout=20)

    assert not app.exception
    assert app.session_state["nav"] == "planning"
    assert app.session_state["last_plan"]["program"] == program
    assert any(
        "Votre itinéraire à Marrakech" in item.value
        for item in app.markdown
    )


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


SAMPLE_PLACE = {
    "name": "Jardin Majorelle",
    "category": "garden",
    "latitude": 31.6415,
    "longitude": -8.0031,
    "city": "Marrakech",
    "address": "Rue Yves Saint Laurent",
    "source_name": "OpenStreetMap",
    "source_url": "https://www.openstreetmap.org/node/1",
}

SAMPLE_PROGRAM = {
    "destination": "Marrakech",
    "days": 1,
    "currency": "MAD",
    "budget": 1500.0,
    "items": [
        {
            "day": 1,
            "places": [SAMPLE_PLACE],
            "restaurant": {
                "name": "Le Jardin",
                "category": "restaurant",
                "latitude": 31.635,
                "longitude": -8.005,
            },
            "accommodation": None,
            "activity": None,
            "opening_notes": [],
        }
    ],
}

SAMPLE_BUDGET_REPORT = {
    "status": "ok",
    "currency": "MAD",
    "budget": 1500.0,
    "known_total": 450.0,
    "known_items": [
        {
            "name": "Riad Bahia",
            "price": 450.0,
            "source_url": "https://www.openstreetmap.org/node/2",
        }
    ],
    "missing_price_items": ["Jardin Majorelle"],
    "unknown_expenses": ["Jardin Majorelle"],
    "indicative_estimate": {"total": 600.0, "currency": "MAD"},
    "budget_status": "within_budget",
    "indicative_status": "within_budget",
    "breakdown": {
        "lodging": 450.0,
        "food": 0.0,
        "activities": 0.0,
        "other": 0.0,
    },
    "daily_estimate": 450.0,
    "errors": [],
    "notes": [],
}

SAMPLE_PLAN_RESPONSE = {
    "conversation": {
        "id": 9,
        "title": "Séjour 1 j à Marrakech",
        "created_at": "2026-12-21T10:00:00",
        "updated_at": "2026-12-21T10:00:00",
    },
    "agent": {
        "query": "Organise-moi un séjour de 1 jour(s) à Marrakech.",
        "language": "fr",
        "intent": "trip_planning",
        "confidence": 0.95,
        "analysis_source": "rules",
        "entities": {"destination": "Marrakech", "duration_days": 1},
        "places": [SAMPLE_PLACE],
        "response": "Programme indicatif de 1 jour à Marrakech.",
        "steps": ["Planification"],
        "program": SAMPLE_PROGRAM,
        "budget_report": SAMPLE_BUDGET_REPORT,
        "budget_validation": {"valid": True, "warnings": [], "errors": []},
        "budget_alternatives": {"needed": False, "alternatives": []},
        "tool_results": [],
    },
    "program": SAMPLE_PROGRAM,
    "budget_report": SAMPLE_BUDGET_REPORT,
    "budget_validation": {"valid": True, "warnings": [], "errors": []},
    "budget_alternatives": {"needed": False, "alternatives": []},
    "places": [SAMPLE_PLACE],
    "steps": ["Planification"],
}


def _run_app_with_nav(nav: str):
    app = AppTest.from_file(APP_PATH)
    app.session_state["auth_token"] = "fake-token"
    app.session_state["nav"] = nav
    app.run(timeout=20)
    return app


def test_dashboard_renders_stats_latest_plan_and_map():
    dashboard = {
        "user": USER,
        "stats": {
            "conversations": 4,
            "messages": 12,
            "history_entries": 7,
            "trip_plans": 3,
            "destinations": 2,
        },
        "recent_history": [
            {
                "id": 1,
                "activity_type": "trip_planning",
                "destination": "Marrakech",
                "request": "Organise 1 jour à Marrakech",
                "response": "Programme indicatif.",
                "created_at": "2026-12-21T10:00:00",
            }
        ],
        "recent_conversations": [
            {
                "id": 9,
                "title": "Séjour à Marrakech",
                "created_at": "2026-12-21T10:00:00",
                "updated_at": "2026-12-21T10:00:00",
            }
        ],
        "latest_plan": {
            "conversation_id": 9,
            "program": SAMPLE_PROGRAM,
            "budget_report": SAMPLE_BUDGET_REPORT,
            "budget_validation": {"valid": True, "warnings": [], "errors": []},
            "places": [SAMPLE_PLACE],
            "created_at": "2026-12-21T10:00:00",
        },
    }

    with (
        patch("frontend.api_client.me", return_value=USER),
        patch("frontend.api_client.get_dashboard", return_value=dashboard),
        patch("frontend.components.map_view.st_folium") as folium_mock,
    ):
        at = _run_app_with_nav("dashboard")
        assert not at.exception
        markdown_values = [item.value for item in at.markdown]
        assert any("Bonjour Alice" in value for value in markdown_values)
        metrics = {metric.label: metric.value for metric in at.metric}
        assert metrics["Conversations"] == "4"
        assert metrics["Messages échangés"] == "12"
        assert metrics["Itinéraires planifiés"] == "3"
        assert metrics["Destinations explorées"] == "2"
        assert any("Jardin Majorelle" in value for value in markdown_values)
        assert any("Dernier itinéraire" in item.value for item in at.subheader)
        assert any(
            "Total approximatif" == metric.label for metric in at.metric
        )
        folium_mock.assert_called_once()
        assert any(
            button.key == "dashboard_open_plan_conversation"
            for button in at.button
        )


def test_planning_map_panel_shows_destination_and_map_summary(monkeypatch):
    from frontend.components import map_view

    monkeypatch.setattr(map_view, "st_folium", lambda *args, **kwargs: None)
    at = AppTest.from_string(
        """
from frontend.components.map_view import render_planning_map

render_planning_map(
    places=[
        {"name": "Jardin Majorelle", "category": "garden", "latitude": 31.6415, "longitude": -8.0031},
        {"name": "Palais Bahia", "category": "museum", "latitude": 31.6215, "longitude": -7.9834},
    ],
    program={
        "destination": "Marrakech",
        "items": [
            {"day": 1, "travel_legs": [{"from_name": "A", "to_name": "B"}]},
            {"day": 2, "travel_legs": []},
        ],
    },
    destination="Marrakech",
    key="planning_map",
)
"""
    ).run()

    assert not at.exception
    assert any("Explorer Marrakech" in item.value for item in at.markdown)
    metrics = {metric.label: metric.value for metric in at.metric}
    assert metrics["Lieux géolocalisés"] == "2"
    assert metrics["Jours planifiés"] == "2"
    assert metrics["Trajets renseignés"] == "1"
    assert any("planning-map-category-chip" in item.value for item in at.markdown)


def test_planning_page_submits_form_and_renders_itinerary_and_budget():
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={"found": False},
        ),
        patch(
            "frontend.api_client.plan_trip",
            return_value=SAMPLE_PLAN_RESPONSE,
        ) as plan_mock,
        patch(
            "frontend.api_client.get_conversation",
            return_value={"messages": []},
        ),
        patch("frontend.components.map_view.st_folium") as folium_mock,
    ):
        at = _run_app_with_nav("planning")
        assert not at.exception
        destination = next(
            field for field in at.text_input if field.label == "Destination"
        )
        destination.set_value("Marrakech")
        submit = next(
            button
            for button in at.button
            if button.label == "Générer mon itinéraire"
        )
        submit.click().run(timeout=20)
        assert not at.exception

        plan_mock.assert_called_once()
        call_kwargs = plan_mock.call_args.kwargs
        assert call_kwargs["destination"] == "Marrakech"
        assert call_kwargs["days"] == 3
        assert call_kwargs["currency"] == "MAD"
        assert call_kwargs["budget"] == 2000.0

        assert at.session_state["conversation_id"] == 9
        saved_plan = at.session_state["last_plan"]
        assert saved_plan["program"]["destination"] == "Marrakech"

        markdown_values = [item.value for item in at.markdown]
        assert any("Votre itinéraire à Marrakech" in value for value in markdown_values)
        assert any("Jardin Majorelle" in value for value in markdown_values)
        assert any("Le Jardin" in value for value in markdown_values)
        metrics = {metric.label: metric.value for metric in at.metric}
        assert metrics["Budget défini"] == "1 500 MAD"
        # Un élément sans prix explicite empêche de calculer un solde fiable.
        assert metrics["Budget restant"] == "Indisponible"
        folium_mock.assert_called_once()
        assert any(
            button.key == "planning_continue_chat" for button in at.button
        )


def test_planning_form_uses_monnaie_label():
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={"found": False},
        ),
    ):
        at = _run_app_with_nav("planning")

    assert not at.exception
    assert any(field.label == "Monnaie" for field in at.selectbox)


def test_budget_summary_displays_pedagogical_total_and_remaining_separately():
    at = AppTest.from_string(
        """
from frontend.components.budget_view import render_budget_summary

render_budget_summary({
    "status": "ok",
    "currency": "MAD",
    "known_total": 0.0,
    "estimated_total": 0.0,
    "estimated_price_items": [],
    "budget": 2000.0,
    "budget_status": "unverified",
    "known_items": [{"name": "Marche", "price": 0, "status": "confirmed"}],
    "missing_price_items": ["Restaurant"],
    "unknown_expenses": ["Restaurant"],
    "breakdown": {"lodging": 0, "food": 0, "activities": 0, "transport": 0, "other": 0},
    "pedagogical_breakdown": {"lodging": 0, "food": 480, "activities": 0, "transport": 150, "other": 300},
    "breakdown_missing": {"lodging": 0, "food": 1, "activities": 0, "transport": 0, "other": 0},
    "pedagogical_estimate": {
        "currency": "MAD",
        "total": 930,
        "assumed_total": 930,
        "complete": True,
        "remaining": 1070,
        "items": [
            {"category": "food", "unit_rate_mad": 80, "quantity": 6, "amount": 480, "currency": "MAD"},
            {"category": "transport", "unit_rate_mad": 25, "quantity": 6, "amount": 150, "currency": "MAD"},
            {"category": "other", "unit_rate_mad": 50, "quantity": 6, "amount": 300, "currency": "MAD"}
        ],
        "assumptions": ["80 MAD par voyageur et restaurant planifié."],
        "note": "Hypothèse pédagogique non sourcée.",
    },
})
"""
    ).run()

    assert not at.exception
    metrics = {metric.label: metric.value for metric in at.metric}
    assert metrics["Total approximatif"] == "≈ 930 MAD"
    assert "Dont estimations sourcées" not in metrics
    assert metrics["Budget restant"] == "≈ 1 070 MAD"
    assert any("Estimation pédagogique" in item.value for item in at.caption)


def test_budget_nav_tab_removed_and_legacy_budget_nav_redirects_to_planning():
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={"found": False},
        ),
    ):
        at = _run_app_with_nav("budget")
        assert not at.exception
        nav_radio = at.radio(key="nav")
        assert "Budget" not in nav_radio.options
        assert nav_radio.options == [
            "Tableau de bord",
            "Assistant",
            "Planification",
            "Mon espace",
        ]
        assert at.session_state["nav"] == "planning"
        assert any(
            "Planification de voyage" in item.value for item in at.markdown
        )


def test_dashboard_budget_action_navigates_to_planning():
    dashboard = {
        "user": USER,
        "stats": {
            "conversations": 0,
            "messages": 0,
            "history_entries": 0,
            "trip_plans": 0,
            "destinations": 0,
        },
        "recent_history": [],
        "recent_conversations": [],
        "latest_plan": None,
    }
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch("frontend.api_client.get_dashboard", return_value=dashboard),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={"found": False},
        ),
    ):
        at = _run_app_with_nav("dashboard")
        assert not at.exception
        at.button(key="dashboard_view_budget").click().run(timeout=20)
        assert not at.exception
        assert at.session_state["nav"] == "planning"
        assert any(
            "Planification de voyage" in item.value for item in at.markdown
        )


def test_budget_page_displays_category_breakdown_amounts_and_percentages():
    report = {
        **SAMPLE_BUDGET_REPORT,
        "known_total": 1000.0,
        "remaining": 500.0,
        "known_items": [
            {"name": "Riad (hotel)", "price": 500.0, "currency": "MAD"},
            {"name": "Restaurant (restaurant)", "price": 250.0, "currency": "MAD"},
            {"name": "Musée (museum)", "price": 150.0, "currency": "MAD"},
            {"name": "Souk (shopping)", "price": 100.0, "currency": "MAD"},
        ],
        "missing_price_items": [],
        "unknown_expenses": [],
        "breakdown": {
            "lodging": 500.0,
            "food": 250.0,
            "activities": 150.0,
            "other": 100.0,
        },
    }
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={
                "found": True,
                "conversation_id": 9,
                "program": SAMPLE_PROGRAM,
                "budget_report": report,
                "budget_validation": {"valid": True, "warnings": [], "errors": []},
                "places": [SAMPLE_PLACE],
                "entities": {"destination": "Marrakech"},
                "created_at": "2026-12-21T10:00:00",
            },
        ),
        patch(
            "frontend.api_client.get_conversation",
            return_value={"messages": []},
        ),
        patch("frontend.components.map_view.st_folium"),
    ):
        at = _run_app_with_nav("planning")
        assert not at.exception
        markdown_values = [item.value for item in at.markdown]
        assert any("Dépenses par catégorie" in value for value in markdown_values)
        for expected in (
            "Hébergement",
            "500 MAD · 50%",
            "Restauration",
            "250 MAD · 25%",
            "Activités & visites",
            "150 MAD · 15%",
            "Autres dépenses",
            "100 MAD · 10%",
        ):
            assert any(expected in value for value in markdown_values), expected


def test_user_space_profile_update_calls_api():
    updated_user = {**USER, "first_name": "Alicia", "email": "alicia@example.com"}

    with (
        patch("frontend.api_client.me", return_value=USER),
        patch("frontend.api_client.get_history", return_value=[]),
        patch(
            "frontend.api_client.update_profile",
            return_value={"message": "Profil mis à jour.", "user": updated_user},
        ) as update_mock,
    ):
        at = _run_app_with_nav("espace")
        assert not at.exception

        first_name = next(
            field for field in at.text_input if field.label == "Prénom"
        )
        first_name.set_value("Alicia")
        email = next(
            field for field in at.text_input if field.label == "Adresse e-mail"
        )
        email.set_value("alicia@example.com")
        submit = next(
            button
            for button in at.button
            if button.label == "Enregistrer le profil"
        )
        submit.click().run(timeout=20)
        assert not at.exception

        update_mock.assert_called_once_with(
            "fake-token",
            first_name="Alicia",
            last_name="Martin",
            email="alicia@example.com",
        )


def test_dashboard_quick_action_navigates_without_widget_state_error():
    dashboard = {
        "user": USER,
        "stats": {
            "conversations": 0,
            "messages": 0,
            "history_entries": 0,
            "trip_plans": 0,
            "destinations": 0,
        },
        "recent_history": [],
        "recent_conversations": [],
        "latest_plan": None,
    }

    with (
        patch("frontend.api_client.me", return_value=USER),
        patch("frontend.api_client.get_dashboard", return_value=dashboard),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={"found": False},
        ),
    ):
        at = _run_app_with_nav("dashboard")
        assert not at.exception
        at.button(key="dashboard_plan_trip").click().run(timeout=20)
        assert not at.exception
        assert at.session_state["nav"] == "planning"
        assert any(
            "Planification de voyage" in item.value for item in at.markdown
        )


def test_dashboard_open_plan_conversation_navigates_to_agent():
    dashboard = {
        "user": USER,
        "stats": {
            "conversations": 1,
            "messages": 2,
            "history_entries": 1,
            "trip_plans": 1,
            "destinations": 1,
        },
        "recent_history": [],
        "recent_conversations": [SAMPLE_PLAN_RESPONSE["conversation"]],
        "latest_plan": {
            "conversation_id": 9,
            "program": SAMPLE_PROGRAM,
            "budget_report": SAMPLE_BUDGET_REPORT,
            "budget_validation": {"valid": True, "warnings": [], "errors": []},
            "places": [SAMPLE_PLACE],
            "created_at": "2026-12-21T10:00:00",
        },
    }
    conversation = SAMPLE_PLAN_RESPONSE["conversation"]

    with (
        patch("frontend.api_client.me", return_value=USER),
        patch("frontend.api_client.get_dashboard", return_value=dashboard),
        patch(
            "frontend.api_client.get_conversations",
            return_value=[conversation],
        ),
        patch(
            "frontend.api_client.get_conversation",
            return_value={**conversation, "messages": []},
        ),
        patch("frontend.components.map_view.st_folium"),
    ):
        at = _run_app_with_nav("dashboard")
        assert not at.exception
        at.button(key="dashboard_open_plan_conversation").click().run(timeout=20)
        assert not at.exception
        assert at.session_state["nav"] == "agent"
        assert at.session_state["conversation_id"] == 9


def test_planning_page_empty_state_shows_hero_and_guidance():
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={"found": False},
        ),
    ):
        at = _run_app_with_nav("planning")
        assert not at.exception
        markdown_values = [item.value for item in at.markdown]
        assert any("planning-hero" in value for value in markdown_values)
        assert any("Planification de voyage" in value for value in markdown_values)
        assert any("planning-form-step" in value for value in markdown_values)
        assert any("Comment ça marche" in value for value in markdown_values)
        assert any("Décrivez votre séjour" in value for value in markdown_values)
        assert any(
            field.label == "Destination" for field in at.text_input
        )
        assert any(
            button.label == "Générer mon itinéraire" for button in at.button
        )


def test_planning_page_renders_structured_itinerary_cards():
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={
                "found": True,
                "conversation_id": 9,
                "program": SAMPLE_PROGRAM,
                "budget_report": SAMPLE_BUDGET_REPORT,
                "budget_validation": {"valid": True, "warnings": [], "errors": []},
                "places": [SAMPLE_PLACE],
                "response": "Programme indicatif de 1 jour à Marrakech.",
                "entities": {"destination": "Marrakech"},
                "created_at": "2026-12-21T10:00:00",
            },
        ),
        patch(
            "frontend.api_client.get_conversation",
            return_value={"messages": []},
        ),
        patch("frontend.components.map_view.st_folium"),
    ):
        at = _run_app_with_nav("planning")
        assert not at.exception
        markdown_values = [item.value for item in at.markdown]
        assert any("planning-result-hero" in value for value in markdown_values)
        assert any("itinerary-day" in value for value in markdown_values)
        assert any("itinerary-day-badge" in value for value in markdown_values)
        assert any("itinerary-slot" in value for value in markdown_values)
        assert any("resp-content" in value for value in markdown_values)
        assert any(
            button.key == "planning_continue_chat" for button in at.button
        )


def test_planning_continue_button_navigates_to_agent():
    conversation = SAMPLE_PLAN_RESPONSE["conversation"]

    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={"found": False},
        ),
        patch(
            "frontend.api_client.plan_trip",
            return_value=SAMPLE_PLAN_RESPONSE,
        ),
        patch(
            "frontend.api_client.get_conversations",
            return_value=[conversation],
        ),
        patch(
            "frontend.api_client.get_conversation",
            return_value={**conversation, "messages": []},
        ),
        patch("frontend.components.map_view.st_folium"),
    ):
        at = _run_app_with_nav("planning")
        destination = next(
            field for field in at.text_input if field.label == "Destination"
        )
        destination.set_value("Marrakech")
        next(
            button
            for button in at.button
            if button.label == "Générer mon itinéraire"
        ).click().run(timeout=20)
        assert not at.exception

        at.button(key="planning_continue_chat").click().run(timeout=20)
        assert not at.exception
        assert at.session_state["nav"] == "agent"
        assert at.session_state["conversation_id"] == 9


def test_budget_open_itinerary_navigates_to_planning():
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={
                "found": True,
                "conversation_id": 9,
                "program": SAMPLE_PROGRAM,
                "budget_report": SAMPLE_BUDGET_REPORT,
                "budget_validation": {"valid": True, "warnings": [], "errors": []},
                "places": [SAMPLE_PLACE],
                "entities": {"destination": "Marrakech"},
                "created_at": "2026-12-21T10:00:00",
            },
        ),
        patch(
            "frontend.api_client.get_conversation",
            return_value={"messages": []},
        ),
        patch("frontend.components.map_view.st_folium"),
    ):
        # Une session héritée sur l'ancien onglet Budget est redirigée vers Planification.
        at = _run_app_with_nav("budget")
        assert not at.exception
        assert at.session_state["nav"] == "planning"
        assert any(
            "Votre itinéraire à Marrakech" in item.value for item in at.markdown
        )
        assert any(
            button.key == "planning_continue_chat" for button in at.button
        )


def test_planning_page_renders_travel_and_optimization_feedback():
    program = {
        **SAMPLE_PROGRAM,
        "items": [
            {
                **SAMPLE_PROGRAM["items"][0],
                "travel_legs": [
                    {
                        "from_name": "Jardin Majorelle",
                        "to_name": "Le Jardin",
                        "mode": "foot",
                        "distance_km": 1.2,
                        "duration_minutes": 15.0,
                        "is_estimate": False,
                        "source_name": "OSRM (OpenStreetMap, foot)",
                        "source_url": (
                            "https://www.openstreetmap.org/directions"
                            "?engine=fossgis_osrm_foot&route="
                            "31.630000,-8.000000;31.650000,-8.020000"
                        ),
                    }
                ],
            }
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
        **SAMPLE_BUDGET_REPORT,
        "known_total": 100.0,
        "budget": 1500.0,
        "budget_status": "within_budget",
        "missing_price_items": [],
        "unknown_expenses": [],
        "known_items": [
            {
                "name": "Riad Bahia",
                "price": 100.0,
                "currency": "MAD",
                "source_url": "https://www.openstreetmap.org/node/2",
            }
        ],
        "breakdown": {
            "lodging": 50.0,
            "food": 20.0,
            "activities": 0.0,
            "transport": 30.0,
            "other": 0.0,
        },
    }
    alternatives = {
        "needed": True,
        "applied": True,
        "changes": [
            {
                "day": 1,
                "slot": "restaurant",
                "previous": "Le Jardin",
                "new": "Resto pas cher",
                "saving": 50.0,
            }
        ],
        "estimated_savings": 50.0,
        "currency": "MAD",
        "alternatives": [
            {
                "action": "free_activities",
                "description": "Privilégier les jardins gratuits.",
            }
        ],
    }
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch(
            "frontend.api_client.get_latest_plan",
            return_value={
                "found": True,
                "conversation_id": 9,
                "program": program,
                "budget_report": report,
                "budget_validation": {"valid": True, "warnings": [], "errors": []},
                "budget_alternatives": alternatives,
                "places": [SAMPLE_PLACE],
                "entities": {"destination": "Marrakech"},
                "created_at": "2026-12-21T10:00:00",
            },
        ),
        patch(
            "frontend.api_client.get_conversation",
            return_value={"messages": []},
        ),
        patch("frontend.components.map_view.st_folium"),
    ):
        at = _run_app_with_nav("planning")
        assert not at.exception
        markdown_values = [item.value for item in at.markdown]
        assert any("itinerary-travel" in value for value in markdown_values)
        assert any("Déplacements" in value for value in markdown_values)
        assert any("1,2 km" in value for value in markdown_values)
        assert any("15 min" in value for value in markdown_values)
        assert any("Transport" in value for value in markdown_values)
        assert any(
            "Privilégier les jardins gratuits." in value for value in markdown_values
        )
        assert any(
            "Optimisation automatique appliquée" in item.value
            and "50 MAD" in item.value
            for item in at.success
        )
        assert any(
            "Jour 1" in item.value
            and "Le Jardin → Resto pas cher" in item.value
            for item in at.caption
        )
