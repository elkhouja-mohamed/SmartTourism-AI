"""Tests d'intégration du graphe LangGraph de l'agent."""

import pytest
from langchain_core.messages import AIMessage

from ai_agent.graph import INTENT_TO_TOOL, route_by_intent, run_agent
from ai_agent.intent import IntentAnalysis, QueryEntities, analyze_query
from ai_agent.nodes import accommodations as accommodations_node
from ai_agent.nodes import activities as activities_node
from ai_agent.nodes import restaurants as restaurants_node
from ai_agent.nodes import tourism_search as tourism_node
from ai_agent.nodes import trip_planning as planning_node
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


def test_graph_trip_planning_builds_itinerary(fake_tool_data):
    state = run_agent(
        "Planifie un séjour de 2 jours à Marrakech", use_llm=False
    )
    assert state["intent"] == Intent.TRIP_PLANNING
    assert state["entities"]["duration_days"] == 2
    assert "Jour 1" in state["response"]
    assert "Jour 2" in state["response"]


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


def test_graph_budget_estimates(fake_tool_data):
    state = run_agent(
        "Combien coûte un voyage de 2 jours à Marrakech avec 300 € ?",
        use_llm=False,
    )
    assert state["intent"] == Intent.BUDGET
    assert "Total estimé" in state["response"]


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
    assert state["budget_report"]["indicative_status"] == "within_budget"
    assert "Jour 1" in state["response"]
    assert "MAD" in state["response"]


def test_graph_modification_without_program_asks_for_precision():
    state = run_agent("Remplace le restaurant du deuxième jour", use_llm=False)

    assert state["clarification_needed"] is True
    assert state["clarification_reason"] == "no_program"
    assert "pas encore de programme" in state["response"]
