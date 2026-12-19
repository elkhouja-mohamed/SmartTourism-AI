"""Tests d'intégration du graphe LangGraph de l'agent."""

import pytest
from langchain_core.messages import AIMessage

from ai_agent.graph import route_by_intent, run_agent
from ai_agent.intent import IntentAnalysis, QueryEntities
from ai_agent.nodes import restaurants as restaurants_node
from ai_agent.nodes import tourism_search as tourism_node
from ai_agent.nodes import trip_planning as planning_node
from ai_agent.state import Intent
from tools.models import Place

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
    assert route_by_intent({"intent": "inconnue"}) == "general"
    assert route_by_intent({}) == "general"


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


def test_run_agent_rejects_empty_query():
    with pytest.raises(ValueError, match="vide"):
        run_agent("   ")
