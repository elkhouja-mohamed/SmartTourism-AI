"""Graphe LangGraph de l'agent touristique intelligent.

Flux principal :
    understand_request -> detect_intent
        -> clarification (si information indispensable manquante) -> END
        -> general (hors périmètre)                                -> END
        -> plan_tools -> execute_tool (boucle tant qu'il reste des outils)
                      -> organize_results -> respond -> END

La mémoire conversationnelle est portée par le checkpointer LangGraph : chaque
conversation utilise un ``thread_id`` dérivé de l'utilisateur et de la
conversation. ``program``, ``entities`` et ``history`` survivent ainsi d'un tour
à l'autre, tandis que les champs de travail (outils, lieux, budget courant)
sont réinitialisés au début de chaque nouveau message.
"""

from __future__ import annotations

from typing import Any
from weakref import WeakKeyDictionary

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph

from ai_agent.context import sanitize_history
from ai_agent.memory import conversation_thread_id
from ai_agent.nodes.accommodations import accommodations_node
from ai_agent.nodes.activities import activities_node
from ai_agent.nodes.budget import budget_node
from ai_agent.nodes.clarification import clarification_node
from ai_agent.nodes.general import general_node
from ai_agent.nodes.organizer import organize_results_node
from ai_agent.nodes.planner import plan_tools_node, route_after_planning
from ai_agent.nodes.responder import respond_node
from ai_agent.nodes.restaurants import restaurant_node
from ai_agent.nodes.tool_executor import execute_tool_node, route_after_tool
from ai_agent.nodes.tourism_search import tourism_search_node
from ai_agent.nodes.trip_planning import trip_planning_node
from ai_agent.nodes.understanding import detect_intent, understand_request
from ai_agent.state import STEPS_RESET, AgentState, Intent

INTENT_TO_NODE: dict[Intent, str] = {
    Intent.TOURISM_SEARCH: "tourism_search",
    Intent.TRIP_PLANNING: "trip_planning",
    Intent.RESTAURANTS: "restaurants",
    Intent.ACCOMMODATIONS: "accommodations",
    Intent.ACTIVITIES: "activities",
    Intent.BUDGET: "budget",
    Intent.GENERAL: "general",
}

# Outil principal associé à chaque intention (utilisé par les tests et les
# intégrations qui inspectent la sélection d'outils).
INTENT_TO_TOOL: dict[Intent, str] = {
    Intent.TOURISM_SEARCH: "search_tourist_places",
    Intent.TRIP_PLANNING: "search_tourist_places",
    Intent.RESTAURANTS: "search_restaurants",
    Intent.ACCOMMODATIONS: "search_accommodations",
    Intent.ACTIVITIES: "search_activities",
    Intent.BUDGET: "calculate_trip_budget",
}

# Mapping intent -> nœud dédié (conservé pour compatibilité des imports).
INTENT_TO_DEDICATED_NODE: dict[Intent, str] = {
    Intent.TOURISM_SEARCH: "tourism_search",
    Intent.TRIP_PLANNING: "trip_planning",
    Intent.RESTAURANTS: "restaurants",
    Intent.ACCOMMODATIONS: "accommodations",
    Intent.ACTIVITIES: "activities",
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


def route_after_intent(state: AgentState) -> str:
    """Demande une clarification avant toute planification si nécessaire."""
    if state.get("clarification_needed"):
        return "clarification"
    return route_by_intent(state)


def _configure_graph(graph: StateGraph) -> StateGraph:
    """Déclare les nœuds, les arêtes et les routages conditionnels."""
    # Nœuds principaux
    graph.add_node("understand_request", understand_request)
    graph.add_node("detect_intent", detect_intent)
    graph.add_node("clarification", clarification_node)
    graph.add_node("plan_tools", plan_tools_node)
    graph.add_node("execute_tool", execute_tool_node)
    graph.add_node("organize_results", organize_results_node)
    graph.add_node("respond", respond_node)

    # Nœuds dédiés (accessibles directement ou via les tests/intégrations)
    graph.add_node("tourism_search", tourism_search_node)
    graph.add_node("trip_planning", trip_planning_node)
    graph.add_node("restaurants", restaurant_node)
    graph.add_node("accommodations", accommodations_node)
    graph.add_node("activities", activities_node)
    graph.add_node("budget", budget_node)
    graph.add_node("general", general_node)

    # Entrée et compréhension
    graph.set_entry_point("understand_request")
    graph.add_edge("understand_request", "detect_intent")

    # Compréhension -> clarification, général ou planification d'outils
    graph.add_conditional_edges(
        "detect_intent",
        route_after_intent,
        {
            "clarification": "clarification",
            "tourism_search": "plan_tools",
            "trip_planning": "plan_tools",
            "restaurants": "plan_tools",
            "accommodations": "plan_tools",
            "activities": "plan_tools",
            "budget": "plan_tools",
            "general": "general",
        },
    )

    # Planification -> exécution d'outils (ou organisation directe si aucun outil)
    graph.add_conditional_edges(
        "plan_tools",
        route_after_planning,
        {
            "execute_tool": "execute_tool",
            "organize_results": "organize_results",
        },
    )

    # Exécution -> boucle tant qu'il reste des outils en attente
    graph.add_conditional_edges(
        "execute_tool",
        route_after_tool,
        {
            "execute_tool": "execute_tool",
            "organize_results": "organize_results",
        },
    )

    # Organisation -> réponse finale -> fin
    graph.add_edge("organize_results", "respond")
    graph.add_edge("respond", END)
    graph.add_edge("clarification", END)

    # Nœuds dédiés et général -> fin
    for node_name in INTENT_TO_DEDICATED_NODE.values():
        graph.add_edge(node_name, END)

    return graph


def build_graph(checkpointer: BaseCheckpointSaver | None = None):
    """Construit et compile le graphe d'état de l'agent.

    Un checkpointer peut être fourni pour persister l'état entre les tours
    d'une même conversation (mémoire ``thread_id``).
    """
    graph = _configure_graph(StateGraph(AgentState))
    return graph.compile(checkpointer=checkpointer)


_compiled_graph_without_checkpointer = None
_compiled_graphs: WeakKeyDictionary[Any, Any] = WeakKeyDictionary()


def get_graph(*, checkpointer: BaseCheckpointSaver | None = None):
    """Retourne le graphe compilé (mis en cache par checkpointer)."""
    global _compiled_graph_without_checkpointer
    if checkpointer is None:
        if _compiled_graph_without_checkpointer is None:
            _compiled_graph_without_checkpointer = build_graph()
        return _compiled_graph_without_checkpointer

    try:
        cached = _compiled_graphs.get(checkpointer)
    except TypeError:
        return build_graph(checkpointer=checkpointer)
    if cached is None:
        cached = build_graph(checkpointer=checkpointer)
        try:
            _compiled_graphs[checkpointer] = cached
        except TypeError:
            pass
    return cached


def reset_graph_cache() -> None:
    """Vide le cache des graphes compilés (utile pour les tests)."""
    global _compiled_graph_without_checkpointer
    _compiled_graph_without_checkpointer = None
    _compiled_graphs.clear()


def get_thread_state(
    *,
    thread_id: str,
    checkpointer: BaseCheckpointSaver,
) -> AgentState | None:
    """Retourne le dernier état persisté d'une conversation (ou None)."""
    graph = get_graph(checkpointer=checkpointer)
    snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
    if snapshot is None or not snapshot.values:
        return None
    return snapshot.values


def _initial_turn_state(
    query: str,
    *,
    history: list[dict[str, str]] | None,
    thread_id: str | None,
    user_id: int | None,
    conversation_id: int | None,
) -> AgentState:
    """Prépare l'entrée d'un nouveau tour sans écraser la mémoire persistante.

    Les champs éphémères sont remis à zéro, ``steps`` est réinitialisé via le
    marqueur ``STEPS_RESET``, et ``program``/``entities`` sont laissés au
    checkpointer lorsqu'il existe. Si un historique est fourni (base de
    données), il remplace celui de l'état pour rester synchronisé.
    """
    initial: dict[str, Any] = {
        "query": query.strip(),
        "steps": [STEPS_RESET],
        "tool_calls": [],
        "tool_results": [],
        "places": [],
        "response": "",
        "error": None,
        "budget_report": None,
        "budget_validation": None,
        "budget_alternatives": None,
        "modification": None,
        "modification_result": None,
        "clarification_needed": False,
        "clarification_reason": None,
        "missing_fields": [],
    }
    if history is not None:
        initial["history"] = sanitize_history(history)
    if thread_id is not None:
        initial["thread_id"] = thread_id
    if user_id is not None:
        initial["user_id"] = user_id
    if conversation_id is not None:
        initial["conversation_id"] = conversation_id
    return initial  # type: ignore[return-value]


def run_agent(
    query: str,
    *,
    llm: BaseChatModel | None = None,
    use_llm: bool = True,
    history: list[dict[str, str]] | None = None,
    thread_id: str | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    user_id: int | None = None,
    conversation_id: int | None = None,
) -> AgentState:
    """Exécute l'agent sur une demande utilisateur et retourne l'état final.

    - ``history`` contient les échanges précédents (`role` / `content`) pour que
      l'agent comprenne les références implicites de la conversation.
    - ``thread_id`` + ``checkpointer`` activent la mémoire persistante
      LangGraph : le programme, les entités et l'historique sont restaurés
      depuis le dernier checkpoint du thread.
    - ``user_id`` et ``conversation_id`` permettent de dériver automatiquement
      le ``thread_id`` isolé par utilisateur si aucun ``thread_id`` explicite
      n'est fourni.
    """
    if not query or not query.strip():
        raise ValueError("La demande utilisateur ne peut pas être vide.")

    if thread_id is None and user_id is not None and conversation_id is not None:
        thread_id = conversation_thread_id(user_id, conversation_id)

    configurable: dict[str, Any] = {
        "use_llm": use_llm,
        "llm": llm,
    }
    use_checkpointer = checkpointer is not None and thread_id is not None
    if use_checkpointer:
        configurable["thread_id"] = thread_id
    config: RunnableConfig = {"configurable": configurable}

    graph = get_graph(checkpointer=checkpointer if use_checkpointer else None)
    initial_state = _initial_turn_state(
        query,
        history=history,
        thread_id=thread_id,
        user_id=user_id,
        conversation_id=conversation_id,
    )
    return graph.invoke(initial_state, config=config)
