"""Graphe LangGraph de l'agent touristique intelligent.

Flux principal :
    understand_request -> detect_intent -> (routage conditionnel) -> handler -> END
"""

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, StateGraph

from ai_agent.nodes.budget import budget_node
from ai_agent.nodes.general import general_node
from ai_agent.nodes.restaurants import restaurant_node
from ai_agent.nodes.tourism_search import tourism_search_node
from ai_agent.nodes.trip_planning import trip_planning_node
from ai_agent.nodes.understanding import detect_intent, understand_request
from ai_agent.state import AgentState, Intent

INTENT_TO_NODE: dict[Intent, str] = {
    Intent.TOURISM_SEARCH: "tourism_search",
    Intent.TRIP_PLANNING: "trip_planning",
    Intent.RESTAURANTS: "restaurants",
    Intent.BUDGET: "budget",
    Intent.GENERAL: "general",
}


def route_by_intent(state: AgentState) -> str:
    """Route l'état vers le nœud correspondant à l'intention détectée."""
    intent = state.get("intent", Intent.GENERAL)
    if isinstance(intent, str):
        try:
            intent = Intent(intent)
        except ValueError:
            intent = Intent.GENERAL
    return INTENT_TO_NODE.get(intent, "general")


def build_graph():
    """Construit et compile le graphe d'état de l'agent."""
    graph = StateGraph(AgentState)

    graph.add_node("understand_request", understand_request)
    graph.add_node("detect_intent", detect_intent)
    graph.add_node("tourism_search", tourism_search_node)
    graph.add_node("trip_planning", trip_planning_node)
    graph.add_node("restaurants", restaurant_node)
    graph.add_node("budget", budget_node)
    graph.add_node("general", general_node)

    graph.set_entry_point("understand_request")
    graph.add_edge("understand_request", "detect_intent")
    graph.add_conditional_edges(
        "detect_intent",
        route_by_intent,
        {
            "tourism_search": "tourism_search",
            "trip_planning": "trip_planning",
            "restaurants": "restaurants",
            "budget": "budget",
            "general": "general",
        },
    )

    for node_name in INTENT_TO_NODE.values():
        graph.add_edge(node_name, END)

    return graph.compile()


_compiled_graph = None


def get_graph():
    """Retourne le graphe compilé (mis en cache)."""
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_graph()
    return _compiled_graph


def run_agent(
    query: str,
    *,
    llm: BaseChatModel | None = None,
    use_llm: bool = True,
) -> AgentState:
    """Exécute l'agent sur une demande utilisateur et retourne l'état final."""
    if not query or not query.strip():
        raise ValueError("La demande utilisateur ne peut pas être vide.")

    config: RunnableConfig = {
        "configurable": {
            "use_llm": use_llm,
            "llm": llm,
        }
    }
    initial_state: AgentState = {"query": query.strip(), "steps": []}
    return get_graph().invoke(initial_state, config=config)
