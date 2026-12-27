"""Tests d'intégration du graphe LangGraph de l'agent."""

import json

import pytest
from langchain_core.messages import AIMessage

from ai_agent.graph import INTENT_TO_TOOL, route_by_intent, run_agent
from ai_agent.intent import IntentAnalysis, QueryEntities, analyze_query
from ai_agent.nodes import accommodations as accommodations_node
from ai_agent.nodes import activities as activities_node
from ai_agent.nodes import restaurants as restaurants_node
from ai_agent.nodes import tourism_search as tourism_node
from ai_agent.nodes import trip_planning as planning_node
from ai_agent.nodes.general import general_node
from ai_agent.nodes.responder import respond_node
from ai_agent.nodes.understanding import detect_intent
from ai_agent.state import Intent
from tools.models import Place, ToolResult

FAKE_PLACES = [
    Place(
        name="Jardin Majorelle",
        category="attraction",
        latitude=31.641,
        longitude=-8.003,
        address="Rue Yves Saint Laurent",
    ),
    Place(
        name="Musée Yves Saint Laurent",
        category="museum",
        latitude=31.642,
        longitude=-8.001,
    ),
]


@pytest.fixture
def fake_tool_data(monkeypatch):
    from datetime import UTC, datetime

    from tools.models import ToolResult

    def fake_accommodations(destination, **kwargs):
        return ToolResult(
            tool="search_accommodations",
            destination=destination,
            retrieved_at=datetime(2026, 12, 21, tzinfo=UTC),
            results=[
                Place(
                    name="Riad Yasmine",
                    category="hotel",
                    latitude=31.63,
                    longitude=-7.99,
                    city=destination,
                    source_url="https://www.openstreetmap.org/node/101",
                ),
            ],
        ).as_dict()

    def fake_activities(destination, **kwargs):
        return ToolResult(
            tool="search_activities",
            destination=destination,
            retrieved_at=datetime(2026, 12, 21, tzinfo=UTC),
            results=[
                Place(
                    name="Cours de cuisine",
                    category="activity",
                    latitude=31.63,
                    longitude=-7.99,
                    city=destination,
                    source_url="https://www.openstreetmap.org/node/102",
                ),
            ],
        ).as_dict()

    monkeypatch.setattr(
        tourism_node,
        "find_tourism_places",
        lambda destination, **kwargs: list(FAKE_PLACES),
    )
    monkeypatch.setattr(
        planning_node,
        "find_tourism_places",
        lambda destination, **kwargs: list(FAKE_PLACES),
    )
    monkeypatch.setattr(
        restaurants_node,
        "find_restaurants",
        lambda destination, **kwargs: [
            Place(
                name="Chez Ali",
                category="restaurant",
                latitude=31.63,
                longitude=-7.99,
                cuisine="marocaine",
            )
        ],
    )
    monkeypatch.setattr(
        accommodations_node,
        "search_accommodations",
        fake_accommodations,
    )
    monkeypatch.setattr(
        activities_node,
        "search_activities",
        fake_activities,
    )


class FakeChatLLM:
    def __init__(self, analysis_result):
        self.analysis_result = analysis_result

    def with_structured_output(self, schema):
        result = self.analysis_result

        class Structured:
            def invoke(self, messages):
                return result

        return Structured()

    def invoke(self, messages):
        return AIMessage(content="Réponse générée par le faux LLM.")


def test_route_by_intent_handles_enum_and_unknown():
    assert route_by_intent({"intent": Intent.BUDGET}) == "budget"
    assert route_by_intent({"intent": "restaurants"}) == "restaurants"
    assert route_by_intent({"intent": "accommodations"}) == "accommodations"
    assert route_by_intent({"intent": "activities"}) == "activities"
    assert route_by_intent({"intent": "inconnue"}) == "general"
    assert route_by_intent({}) == "general"
    assert INTENT_TO_TOOL[Intent.RESTAURANTS] == "search_restaurants"
    assert INTENT_TO_TOOL[Intent.ACCOMMODATIONS] == "search_accommodations"
    assert INTENT_TO_TOOL[Intent.ACTIVITIES] == "search_activities"


def test_graph_general_uses_rules_without_llm():
    state = run_agent("Bonjour", use_llm=False)
    assert state["intent"] == Intent.GENERAL
    assert state["analysis_source"] == "rules"
    assert "agent intelligent" in state["response"].lower()
    assert len(state["steps"]) == 3


def test_graph_tourism_search_runs_tools_and_responds(fake_tool_data):
    state = run_agent("Que visiter à Marrakech ?", use_llm=False)
    assert state["intent"] == Intent.TOURISM_SEARCH
    assert state["entities"]["destination"] == "Marrakech"
    assert len(state["places"]) == 2
    assert "Jardin Majorelle" in state["response"]
    assert any("OpenStreetMap" in step for step in state["steps"])


def test_tourism_search_falls_back_to_web_and_uses_gemini_when_osm_is_empty(
    monkeypatch,
):
    from ai_agent.nodes import tool_executor

    captured = {"searches": [], "prompts": []}
    web_result = {
        "status": "ok",
        "query": "attractions in Ouarzazate",
        "retrieved_at": "2026-12-27T12:00:00Z",
        "results": [
            {
                "title": "Kasbah Taourirt — tourism information",
                "url": "https://tourism.example/taourirt",
                "content": "Kasbah Taourirt is a historic attraction in Ouarzazate.",
            }
        ],
        "errors": [],
    }

    def empty_local_search(destination, **kwargs):
        return {
            "tool": "search_tourist_places",
            "destination": destination,
            "status": "empty",
            "count": 0,
            "results": [],
            "sources": [],
            "errors": ["Aucun résultat disponible."],
        }

    def fake_web_search(query, **kwargs):
        captured["searches"].append((query, kwargs))
        return web_result

    class StructuredIntentLLM:
        def invoke(self, messages):
            return IntentAnalysis(
                intent=Intent.TOURISM_SEARCH,
                confidence=0.95,
                entities=QueryEntities(destination="Ouarzazate"),
                reasoning="Recherche touristique explicite.",
            )

    class GeminiLLM:
        def with_structured_output(self, schema):
            return StructuredIntentLLM()

        def invoke(self, messages):
            captured["prompts"].append(messages)
            return AIMessage(
                content=(
                    "Les résultats Web mentionnent Kasbah Taourirt à "
                    "Ouarzazate. Vérifiez les informations auprès d’une source "
                    "officielle avant la visite."
                )
            )

    monkeypatch.setattr(tool_executor, "search_tourist_places", empty_local_search)
    monkeypatch.setattr(tool_executor, "search_web", fake_web_search)
    state = run_agent(
        "Pour qu’elle soit connue de Ouarzazate",
        llm=GeminiLLM(),
        use_llm=True,
    )

    assert state["intent"] == Intent.TOURISM_SEARCH
    assert state["entities"]["destination"] == "Ouarzazate"
    assert state["places"] == []
    assert len(captured["searches"]) == 1
    search_query, search_kwargs = captured["searches"][0]
    assert "Ouarzazate" in search_query
    assert "attractions" in search_query
    assert search_kwargs == {"max_results": 6}
    assert "Kasbah Taourirt" in state["response"]
    assert "https://tourism.example/taourirt" in state["response"]
    assert "Kasbah Taourirt" in captured["prompts"][0][1][1]
    assert "https://tourism.example/taourirt" in captured["prompts"][0][1][1]
    assert any("recherche Web Tavily: 1 résultat(s)" in step for step in state["steps"])


def test_tourism_search_reports_when_local_and_web_sources_are_unavailable():
    class UnexpectedLLM:
        calls = 0

        def invoke(self, messages):
            self.calls += 1
            return AIMessage(content="Une attraction inventée.")

    llm = UnexpectedLLM()
    state = respond_node(
        {
            "intent": Intent.TOURISM_SEARCH,
            "language": "fr",
            "entities": {"destination": "Ouarzazate"},
            "places": [],
            "tool_results": [
                {
                    "web_fallback": {"provider": "Tavily"},
                    "tavily_search": {
                        "status": "disabled",
                        "results": [],
                        "errors": ["Tavily désactivé."],
                    },
                }
            ],
        },
        {"configurable": {"llm": llm}},
    )

    assert llm.calls == 0
    assert "recherche Web est désactivée" in state["response"]
    assert "Tavily" in state["response"]


def test_graph_trip_planning_builds_itinerary(fake_tool_data):
    state = run_agent(
        "Planifie un séjour de 2 jours à Marrakech", use_llm=False
    )
    assert state["intent"] == Intent.TRIP_PLANNING
    assert state["entities"]["duration_days"] == 2
    assert state["program"]["currency"] == "MAD"
    assert state["budget_report"]["currency"] == "MAD"
    assert "Planification" in state["response"]
    assert "Jour 1" not in state["response"]
    assert "Jour 2" not in state["response"]


def test_trip_response_uses_structured_program_without_calling_llm():
    class UnexpectedLLMCall:
        def invoke(self, messages):
            raise AssertionError("The deterministic itinerary response needs no LLM call")

    state = respond_node(
        {
            "intent": Intent.TRIP_PLANNING,
            "query": "Plan de 2 jours à Ouarzazate",
            "entities": {"destination": "Ouarzazate", "duration_days": 2},
            "places": [],
            "program": {
                "destination": "Ouarzazate",
                "days": 2,
                "items": [
                    {"day": 1, "places": [{"name": "Kasbah Taourirt"}]},
                    {"day": 2, "places": [{"name": "Musée du Cinéma"}]},
                ],
            },
            "history": [],
        },
        {"configurable": {"llm": UnexpectedLLMCall()}},
    )

    assert "Planification" in state["response"]
    assert "Kasbah Taourirt" not in state["response"]
    assert "Musée du Cinéma" not in state["response"]
    assert "Matin :" not in state["response"]
    assert "Découverte culturelle" not in state["response"]


def test_trip_response_explains_when_no_verified_program_items_exist():
    class UnexpectedLLMCall:
        def invoke(self, messages):
            raise AssertionError("An empty itinerary response needs no LLM call")

    state = respond_node(
        {
            "intent": Intent.TRIP_PLANNING,
            "query": "Planifie 2 jours à Ouarzazate",
            "entities": {"destination": "Ouarzazate", "duration_days": 2},
            "places": [],
            "program": {
                "destination": "Ouarzazate",
                "days": 2,
                "items": [{"day": 1, "places": []}, {"day": 2, "places": []}],
            },
            "history": [],
        },
        {"configurable": {"llm": UnexpectedLLMCall()}},
    )

    assert "n’ai pas trouvé" in state["response"]
    assert "imaginaire" not in state["response"]


def test_deterministic_trip_response_uses_arabic_and_darija():
    from ai_agent.nodes.responder import respond_node

    base_state = {
        "intent": Intent.TRIP_PLANNING,
        "query": "Plan de 1 jour à Ouarzazate",
        "entities": {"destination": "Ouarzazate", "duration_days": 1},
        "places": [],
        "program": {
            "destination": "Ouarzazate",
            "days": 1,
            "items": [
                {
                    "day": 1,
                    "places": [{"name": "Kasbah Taourirt"}],
                }
            ],
        },
        "budget_report": {
            "known_total": 1200,
            "currency": "MAD",
            "budget": 2000,
            "budget_status": "within_budget",
            "missing_price_items": [{"name": "Hébergement"}],
            "pedagogical_estimate": {
                "total": 1715,
                "currency": "MAD",
            },
        },
        "history": [],
    }
    config = {"configurable": {"use_llm": False}}

    arabic_state = respond_node({**base_state, "language": "ar"}, config)
    darija_state = respond_node({**base_state, "language": "darija"}, config)

    assert "التخطيط" in arabic_state["response"]
    assert "اليوم 1" not in arabic_state["response"]
    assert "1715 MAD" in arabic_state["response"]
    assert "Programme indicatif" not in arabic_state["response"]
    assert "التخطيط" in darija_state["response"]
    assert "نهار 1" not in darija_state["response"]
    assert "1715 MAD" in darija_state["response"]


def test_empty_itinerary_explanation_uses_detected_language():
    from ai_agent.nodes.responder import respond_node

    state = respond_node(
        {
            "intent": Intent.TRIP_PLANNING,
            "query": "خطط يومين في ورزازات",
            "language": "ar",
            "entities": {"destination": "Ouarzazate", "duration_days": 2},
            "places": [],
            "program": {
                "destination": "Ouarzazate",
                "days": 2,
                "items": [{"day": 1, "places": []}, {"day": 2, "places": []}],
            },
            "history": [],
        },
        {"configurable": {"use_llm": False}},
    )

    assert "لم أجد أماكن" in state["response"]
    assert "suggestions inventées" not in state["response"]


def test_question_about_existing_day_skips_intent_call_and_new_planning():
    query = "Chno kayn f jour 1 ?"

    class UnexpectedLLMCall:
        def with_structured_output(self, schema):
            raise AssertionError("A saved itinerary question has a known intent")

    detected = detect_intent(
        {
            "query": query,
            "normalized_query": query,
            "history": [],
            "entities": {"destination": "Ouarzazate"},
            "program": {
                "destination": "Ouarzazate",
                "days": 2,
                "items": [{"day": 1, "places": [{"name": "Kasbah Taourirt"}]}],
            },
        },
        {"configurable": {"llm": UnexpectedLLMCall()}},
    )

    assert detected["intent"] == Intent.GENERAL
    assert not detected["clarification_needed"]


def test_greeting_with_saved_itinerary_does_not_reuse_trip_intent():
    class MisclassifyingLLM:
        def with_structured_output(self, schema):
            class Structured:
                def invoke(self, messages):
                    return IntentAnalysis(
                        intent=Intent.TRIP_PLANNING,
                        confidence=0.99,
                        entities=QueryEntities(
                            destination="Boumalne Dades",
                            duration_days=3,
                            budget=2000,
                        ),
                    )

            return Structured()

    detected = detect_intent(
        {
            "query": "bonjour",
            "normalized_query": "bonjour",
            "history": [
                {"role": "user", "content": "Planifie 3 jours à Boumalne Dades"},
                {"role": "assistant", "content": "Voici ton programme."},
            ],
            "entities": {"destination": "Boumalne Dades"},
            "program": {
                "destination": "Boumalne Dades",
                "days": 3,
                "items": [{"day": 1, "places": [{"name": "Gorges du Dadès"}]}],
            },
        },
        {"configurable": {"llm": MisclassifyingLLM()}},
    )

    assert detected["intent"] == Intent.GENERAL
    assert detected["analysis_source"] == "rules"
    assert not detected["clarification_needed"]


def test_general_chat_uses_plan_context_without_redundant_web_search(monkeypatch):
    from ai_agent.nodes import general as general_node_module

    def unexpected_web_search(*args, **kwargs):
        raise AssertionError("A saved itinerary question does not need Tavily")

    monkeypatch.setattr(general_node_module, "search_web", unexpected_web_search)

    class ContextChatLLM:
        messages = None

        def invoke(self, messages):
            self.messages = messages
            return AIMessage(content="Le jour 1 comprend la Kasbah Taourirt.")

    llm = ContextChatLLM()
    state = general_node(
        {
            "query": "Chno kayn f jour 1 ?",
            "language": "darija",
            "history": [],
            "entities": {"destination": "Ouarzazate"},
            "program": {
                "destination": "Ouarzazate",
                "days": 2,
                "items": [{"day": 1, "places": [{"name": "Kasbah Taourirt"}]}],
            },
        },
        {"configurable": {"llm": llm}},
    )

    assert state["response"].startswith("Le jour 1 comprend la Kasbah Taourirt.")
    assert "Kasbah Taourirt" in llm.messages[1][1]
    assert "https://museum.example/prices" not in llm.messages[1][1]
    assert "darija marocaine" in llm.messages[0][1]
    assert "ne fabrique aucun nom de lieu" in llm.messages[0][1].lower()


def test_general_chat_searches_current_prices_and_cites_sources(monkeypatch):
    from ai_agent.nodes import general as general_node_module

    captured = {}

    def fake_search(query, **kwargs):
        captured["query"] = query
        captured["kwargs"] = kwargs
        return {
            "status": "ok",
            "retrieved_at": "2026-12-27T12:00:00Z",
            "results": [
                {
                    "title": "Tarif officiel",
                    "url": "https://museum.example/prices",
                    "content": "Le tarif publié est de 80 MAD.",
                }
            ],
        }

    monkeypatch.setattr(general_node_module, "search_web", fake_search)

    class ContextChatLLM:
        messages = None

        def invoke(self, messages):
            self.messages = messages
            return AIMessage(content="Le tarif trouvé est de 80 MAD, à confirmer.")

    llm = ContextChatLLM()
    state = general_node(
        {
            "query": "Quel est le tarif actuel du Musée du Cinéma ?",
            "language": "fr",
            "history": [],
            "entities": {"destination": "Ouarzazate"},
        },
        {"configurable": {"llm": llm}},
    )

    assert "tarif actuel" in captured["query"].lower()
    assert captured["kwargs"] == {"max_results": 6}
    assert "80 MAD" in llm.messages[1][1]
    assert "https://museum.example/prices" in state["response"]
    assert state["tool_results"][0]["tool"] == "search_web"


def test_general_chat_does_not_search_for_greetings(monkeypatch):
    from ai_agent.nodes import general as general_node_module

    def unexpected_web_search(*args, **kwargs):
        raise AssertionError("A greeting does not need Tavily")

    monkeypatch.setattr(general_node_module, "search_web", unexpected_web_search)

    class GreetingLLM:
        def invoke(self, messages):
            return AIMessage(content="Bonjour ! Comment puis-je vous aider ?")

    state = general_node(
        {
            "query": "Bonjour",
            "language": "fr",
            "history": [],
            "entities": {},
        },
        {"configurable": {"llm": GreetingLLM()}},
    )

    assert state["response"] == "Bonjour ! Comment puis-je vous aider ?"
    assert state["tool_results"] == []


def test_graph_restaurants_returns_places(fake_tool_data):
    state = run_agent("Où manger à Marrakech ?", use_llm=False)
    assert state["intent"] == Intent.RESTAURANTS
    assert [place["name"] for place in state["places"]] == ["Chez Ali"]
    assert "Chez Ali" in state["response"]


def test_graph_accommodations_routes_and_adds_source_links(monkeypatch):
    from datetime import UTC, datetime

    def fake_search(destination, **kwargs):
        place = Place(
            name="Riad Yasmine",
            category="hotel",
            latitude=31.63,
            longitude=-7.99,
            city=destination,
            source_name="OpenStreetMap (Overpass)",
            source_url="https://www.openstreetmap.org/node/123",
            retrieved_at=datetime(2026, 12, 21, tzinfo=UTC),
        )
        return ToolResult(
            tool="search_accommodations",
            destination=destination,
            retrieved_at=datetime(2026, 12, 21, tzinfo=UTC),
            results=[place],
            sources=[],
        )

    monkeypatch.setattr(
        accommodations_node,
        "search_accommodations",
        fake_search,
    )

    state = run_agent("Hôtels à Marrakech", use_llm=False)

    assert state["intent"] == Intent.ACCOMMODATIONS
    assert state["entities"]["destination"] == "Marrakech"
    assert [place["name"] for place in state["places"]] == ["Riad Yasmine"]
    assert "https://www.openstreetmap.org/node/123" in state["response"]
    assert state["places"][0]["price"] is None
    assert state["places"][0]["availability"] is None


def test_graph_activities_routes_and_uses_interests(monkeypatch):
    from datetime import UTC, datetime

    captured = {}

    def fake_search(destination, **kwargs):
        captured.update(kwargs)
        place = Place(
            name="Musée de la ville",
            category="museum",
            latitude=31.63,
            longitude=-7.99,
            city=destination,
            source_name="OpenStreetMap (Overpass)",
            source_url="https://www.openstreetmap.org/node/456",
        )
        return ToolResult(
            tool="search_activities",
            destination=destination,
            retrieved_at=datetime(2026, 12, 21, tzinfo=UTC),
            results=[place],
            sources=[],
        )

    monkeypatch.setattr(activities_node, "search_activities", fake_search)

    state = run_agent(
        "Activités culturelles à Marrakech",
        use_llm=False,
    )

    assert state["intent"] == Intent.ACTIVITIES
    assert state["entities"]["destination"] == "Marrakech"
    assert "culture" in captured["interests"]
    assert [place["name"] for place in state["places"]] == ["Musée de la ville"]
    assert "https://www.openstreetmap.org/node/456" in state["response"]


def test_graph_accommodations_without_destination_asks_for_clarification():
    state = run_agent("Je cherche un hôtel", use_llm=False)
    assert state["intent"] == Intent.ACCOMMODATIONS
    assert "destination" in state["response"].lower()
    assert state["places"] == []


def test_graph_budget_separates_pedagogical_estimate_from_missing_source_prices(
    fake_tool_data,
    monkeypatch,
):
    from planner import budget as planning_budget

    monkeypatch.setattr(
        planning_budget,
        "convert_to_mad",
        lambda amount, currency: {
            "amount": amount * 10,
            "source_name": "Exchange source",
            "source_url": "https://rates.example/latest",
        },
    )
    state = run_agent(
        "Combien coûte un voyage de 2 jours à Marrakech avec 300 € ?",
        use_llm=False,
    )
    assert state["intent"] == Intent.BUDGET
    assert "Estimation pédagogique non sourcée" in state["response"]
    assert "Estimation totale indisponible" not in state["response"]
    assert state["budget_report"]["estimated_price_items"] == []
    assert state["budget_report"]["pedagogical_estimate"]["complete"] is True
    assert "300 EUR" in state["response"]


def test_graph_missing_destination_asks_for_clarification(fake_tool_data):
    state = run_agent("Que visiter ?", use_llm=False)
    assert state["intent"] == Intent.TOURISM_SEARCH
    assert "destination" in state["response"].lower()
    assert state["places"] == []


def test_graph_uses_injected_llm_for_analysis_and_answer(fake_tool_data):
    fake_llm = FakeChatLLM(
        IntentAnalysis(
            intent=Intent.TOURISM_SEARCH,
            confidence=0.98,
            entities=QueryEntities(destination="Marrakech"),
            reasoning="Recherche de lieux",
        )
    )

    state = run_agent("Que voir à Marrakech ?", llm=fake_llm)

    assert state["analysis_source"] == "llm"
    assert state["intent"] == Intent.TOURISM_SEARCH
    assert state["response"] == "Réponse générée par le faux LLM."


def test_graph_falls_back_to_rules_when_llm_fails(fake_tool_data):
    class BrokenLLM:
        def with_structured_output(self, schema):
            class Structured:
                def invoke(self, messages):
                    raise RuntimeError("LLM indisponible")

            return Structured()

        def invoke(self, messages):
            raise RuntimeError("LLM indisponible")

    state = run_agent("Que visiter à Marrakech ?", llm=BrokenLLM())

    assert state["analysis_source"] == "rules"
    assert state["intent"] == Intent.TOURISM_SEARCH
    assert "Jardin Majorelle" in state["response"]


def test_graph_run_agent_rejects_empty_query():
    with pytest.raises(ValueError, match="vide"):
        run_agent("   ")


def test_graph_uses_history_to_resolve_follow_up(fake_tool_data):
    state = run_agent(
        "Où manger ?",
        history=[
            {"role": "user", "content": "Planifie 3 jours à Marrakech"},
            {
                "role": "assistant",
                "content": "Voici un programme pour Marrakech.",
            },
        ],
        use_llm=False,
    )

    assert state["intent"] == Intent.RESTAURANTS
    assert state["entities"]["destination"] == "Marrakech"
    assert "Chez Ali" in state["response"]


def test_analyze_query_sends_history_to_llm():
    captured: dict = {}

    class HistoryLLM:
        def with_structured_output(self, schema):
            class Structured:
                def invoke(self, messages):
                    captured["messages"] = messages
                    return IntentAnalysis(
                        intent=Intent.BUDGET,
                        confidence=0.9,
                        entities=QueryEntities(destination="Marrakech"),
                    )

            return Structured()

        def invoke(self, messages):  # pragma: no cover - non utilisé ici
            raise AssertionError("Le LLM de réponse ne doit pas être appelé")

    analysis = analyze_query(
        "Et avec 500 € ?",
        llm=HistoryLLM(),
        history=[
            {"role": "user", "content": "Planifie 3 jours à Marrakech"},
            {"role": "assistant", "content": "Voici un itinéraire."},
        ],
    )

    assert analysis.intent == Intent.BUDGET
    assert analysis.entities.destination == "Marrakech"
    roles = [role for role, _ in captured["messages"]]
    assert roles == ["system", "human", "ai", "human"]
    assert "Planifie 3 jours à Marrakech" in captured["messages"][1][1]


def test_graph_multi_category_request_runs_several_tools(fake_tool_data):
    state = run_agent(
        "Trouve-moi des restaurants et des hôtels à Marrakech",
        use_llm=False,
    )

    tools = [result["tool"] for result in state["tool_results"]]
    assert "search_restaurants" in tools
    assert "search_accommodations" in tools
    names = {place["name"] for place in state["places"]}
    assert {"Chez Ali", "Riad Yasmine"} <= names
    assert "Chez Ali" in state["response"]
    assert "Riad Yasmine" in state["response"]


def test_graph_trip_planning_executes_all_tools_and_validates_budget(fake_tool_data):
    state = run_agent(
        "Organise un séjour de 3 jours à Marrakech avec un budget de 2000 DH",
        use_llm=False,
    )

    assert state["intent"] == Intent.TRIP_PLANNING
    tools = {result["tool"] for result in state["tool_results"]}
    assert tools == {
        "search_tourist_places",
        "search_restaurants",
        "search_accommodations",
        "search_activities",
        "calculate_trip_budget",
    }
    assert state["program"]["days"] == 3
    assert [item["day"] for item in state["program"]["items"]] == [1, 2, 3]
    assert state["budget_report"]["budget_status"] == "unverified"
    assert state["budget_report"]["indicative_status"] is None
    assert "Planification" in state["response"]
    assert "Jour 1" not in state["response"]


def test_graph_modification_without_program_asks_for_precision():
    state = run_agent("Remplace le restaurant du deuxième jour", use_llm=False)

    assert state["clarification_needed"] is True
    assert state["clarification_reason"] == "no_program"
    assert "pas encore de programme" in state["response"]


def test_graph_planning_auto_optimizes_over_budget_with_travel_breakdown(
    monkeypatch,
):
    from datetime import UTC, datetime

    from ai_agent.nodes import tool_executor as tool_executor_module

    def place(
        name,
        category,
        latitude,
        longitude,
        price,
        source_url,
    ):
        return Place(
            name=name,
            category=category,
            latitude=latitude,
            longitude=longitude,
            city="Marrakech",
            price=price,
            price_currency="MAD",
            source_name="Office officiel du tourisme",
            source_url=source_url,
        )

    results = {
        "search_tourist_places": [
            place(
                "Palais payant",
                "attraction",
                31.631,
                -8.001,
                "150 MAD",
                "https://tourisme.gov.ma/palais",
            ),
            place(
                "Jardin gratuit",
                "leisure",
                31.632,
                -8.002,
                "Gratuit",
                "https://tourisme.gov.ma/jardin",
            ),
        ],
        "search_restaurants": [
            place(
                "Resto cher",
                "restaurant",
                31.633,
                -8.003,
                "200 MAD",
                "https://tourisme.gov.ma/resto-cher",
            ),
            place(
                "Resto pas cher",
                "restaurant",
                31.634,
                -8.004,
                "20 MAD",
                "https://tourisme.gov.ma/resto-pas-cher",
            ),
        ],
        "search_accommodations": [
            place(
                "Riad cher",
                "hotel",
                31.635,
                -8.005,
                "300 MAD",
                "https://tourisme.gov.ma/riad-cher",
            ),
            place(
                "Auberge",
                "hostel",
                31.636,
                -8.006,
                "50 MAD",
                "https://tourisme.gov.ma/auberge",
            ),
        ],
        "search_activities": [
            place(
                "Activité chère",
                "activity",
                31.637,
                -8.007,
                "100 MAD",
                "https://tourisme.gov.ma/activite-chere",
            ),
            place(
                "Balade libre",
                "activity",
                31.638,
                -8.008,
                "Gratuit",
                "https://tourisme.gov.ma/balade",
            ),
        ],
    }
    retrieved_at = datetime(2026, 12, 21, tzinfo=UTC)
    for tool_name, places in results.items():
        payload = ToolResult(
            tool=tool_name,
            destination="Marrakech",
            retrieved_at=retrieved_at,
            results=places,
        ).as_dict()
        monkeypatch.setattr(
            tool_executor_module,
            tool_name,
            lambda destination, _payload=payload, **kwargs: _payload,
        )

    state = run_agent(
        "Organise un séjour de 1 jour à Marrakech avec un budget de 200 MAD "
        "sans voiture",
        use_llm=False,
    )

    assert state["intent"] == Intent.TRIP_PLANNING
    assert state["entities"]["constraints"] == ["sans voiture"]
    program = state["program"]
    assert program["travel_mode"] == "foot"
    assert program["travel_summary"]["leg_count"] >= 1
    assert program["travel_summary"]["estimated_legs"] >= 1
    day = program["items"][0]
    assert day["places"][0]["name"] == "Jardin gratuit"
    assert day["restaurant"]["name"] == "Resto pas cher"
    assert day["accommodation"]["name"] == "Auberge"
    assert day["activity"]["name"] == "Balade libre"
    assert day["transport_items"]
    assert day["transport_items"][0]["category"] == "transport"

    report = state["budget_report"]
    assert report["known_total"] == 70.0
    assert report["budget"] == 200.0
    assert report["budget_status"] == "unverified"
    assert report["indicative_status"] == "within_budget"
    assert report["breakdown"] == {
        "lodging": 50.0,
        "food": 20.0,
        "activities": 0.0,
        "transport": 0.0,
        "other": 0.0,
    }
    assert sum(report["breakdown"].values()) == report["known_total"]
    assert report["missing_price_items"] == []
    validation = state["budget_validation"]
    assert validation["valid"] is False
    traceability = validation["price_traceability"]
    assert traceability["reliability_level"] == "medium"
    assert traceability["official_items"] == 0
    assert traceability["verified_items"] == 0

    alternatives = state["budget_alternatives"]
    assert alternatives["needed"] is True
    assert alternatives["applied"] is True
    assert alternatives["before_total"] == 750.0
    assert alternatives["after_total"] == 70.0
    assert alternatives["estimated_savings"] == 680.0
    assert {change["slot"] for change in alternatives["changes"]} == {
        "activity",
        "restaurant",
        "place",
        "accommodation",
    }
    assert any(
        "Optimisation automatique" in step for step in state["steps"]
    )
    assert "Optimisation automatique appliquée" in state["response"]
    assert "Planification" in state["response"]
    assert "Jour 1" not in state["response"]


def test_graph_planning_uses_tavily_prices_for_all_categories_in_budget(
    monkeypatch,
):
    from datetime import UTC, datetime

    from ai_agent.nodes import tool_executor as tool_executor_module
    from planner import itinerary as itinerary_module
    from tools import tavily_search

    monkeypatch.setattr(
        itinerary_module.routing,
        "route_path",
        lambda _stops, _mode: [],
    )
    retrieved_at = datetime(2026, 12, 21, tzinfo=UTC)

    def make_result(tool_name, name, category, latitude, longitude):
        return ToolResult(
            tool=tool_name,
            destination="Marrakech",
            retrieved_at=retrieved_at,
            results=[
                Place(
                    name=name,
                    category=category,
                    latitude=latitude,
                    longitude=longitude,
                    city="Marrakech",
                    source_url=f"https://www.openstreetmap.org/node/{abs(hash(name)) % 1000}",
                )
            ],
        )

    catalog = {
        "search_tourist_places": make_result(
            "search_tourist_places", "Jardin Majorelle", "attraction", 31.641, -8.003
        ),
        "search_restaurants": make_result(
            "search_restaurants", "Chez Ali", "restaurant", 31.630, -7.990
        ),
        "search_accommodations": make_result(
            "search_accommodations", "Riad Yasmine", "hotel", 31.640, -7.995
        ),
        "search_activities": make_result(
            "search_activities", "Cours de cuisine", "activity", 31.645, -7.992
        ),
    }
    for tool_name, result in catalog.items():
        payload = result.as_dict()
        monkeypatch.setattr(
            tool_executor_module,
            tool_name,
            lambda destination, _payload=payload, **kwargs: {
                **json.loads(json.dumps(_payload)),
                "destination": destination,
            },
        )

    def fake_search_web(query, **kwargs):
        if "chambre par nuit" in query:
            title, content = "Riad Yasmine tarifs", (
                "Chambre double au Riad Yasmine : 600 MAD par nuit."
            )
        elif "menu, repas" in query:
            title, content = "Chez Ali menu", (
                "Menu du jour chez Chez Ali : 80 MAD par personne."
            )
        elif "tarif d'entrée" in query:
            title, content = "Jardin Majorelle billets", (
                "Billet d'entrée du Jardin Majorelle : 70 MAD."
            )
        else:
            title, content = "Cours de cuisine Marrakech", (
                "Cours de cuisine : 300 MAD par personne."
            )
        return {
            "status": "ok",
            "retrieved_at": "2026-12-25T12:00:00+00:00",
            "results": [
                {
                    "title": title,
                    "url": f"https://web.example/{slug(query)}",
                    "content": content,
                }
            ],
        }

    def slug(value):
        return "tarif" if "chambre" in value else "prix"

    monkeypatch.setattr(tavily_search, "search_web", fake_search_web)

    state = run_agent(
        "Organise un séjour de 1 jour à Marrakech pour 2 adultes",
        use_llm=False,
    )

    assert state["intent"] == Intent.TRIP_PLANNING
    report = state["budget_report"]
    assert report["known_total"] == 1430.0
    assert report["estimated_total"] == 1430.0
    assert report["confirmed_total"] == 0.0
    assert report["breakdown"] == {
        "lodging": 600.0,
        "food": 160.0,
        "activities": 670.0,
        "transport": 0.0,
        "other": 0.0,
    }
    assert report["budget_status"] == "unverified"
    assert len(report["known_items"]) == 4
    assert all(
        item["status"] == "estimated"
        and item["validation_status"] == "single_source_unverified"
        and item["source_url"].startswith("https://web.example/")
        and item["retrieved_at"] == "2026-12-25T12:00:00+00:00"
        and item["price_evidence"]
        for item in report["known_items"]
    )
