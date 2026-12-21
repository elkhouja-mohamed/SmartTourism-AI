"""État partagé du graphe LangGraph et intentions reconnues."""

from enum import Enum
from typing import Annotated, Any, TypedDict


class Intent(str, Enum):
    """Intentions touristiques prises en charge par l'agent."""

    TOURISM_SEARCH = "tourism_search"
    TRIP_PLANNING = "trip_planning"
    RESTAURANTS = "restaurants"
    ACCOMMODATIONS = "accommodations"
    ACTIVITIES = "activities"
    BUDGET = "budget"
    GENERAL = "general"


# Marqueur interne permettant de réinitialiser le journal des étapes au début
# de chaque nouveau tour utilisateur, même lorsque l'état est repris depuis un
# checkpoint LangGraph (le reducer `operator.add` conserverait sinon les étapes
# des tours précédents).
STEPS_RESET = "__reset_steps__"


def merge_steps(left: list[str] | None, right: list[str] | None) -> list[str]:
    """Concatène les étapes, sauf si le nouveau lot demande une remise à zéro."""
    left_steps = list(left or [])
    right_steps = list(right or [])
    if STEPS_RESET in right_steps:
        return [step for step in right_steps if step != STEPS_RESET]
    return [*left_steps, *right_steps]


class AgentState(TypedDict, total=False):
    """État transmis entre les nœuds du graphe et persisté par checkpoint.

    `steps` accumule le journal des étapes exécutées (reducer `operator.add`)
    afin de pouvoir exposer la trace de raisonnement de l'agent. Les champs
    `program`, `history` et `entities` sont conservés entre les tours d'une
    même conversation grâce au checkpointer LangGraph.
    """

    query: str
    normalized_query: str
    history: list[dict[str, str]]
    language: str
    intent: Intent
    confidence: float
    analysis_source: str
    entities: dict[str, Any]
    places: list[dict[str, Any]]
    response: str
    error: str | None
    steps: Annotated[list[str], merge_steps]

    # Mémoire conversationnelle et orchestration autonome
    program: dict[str, Any] | None
    modification: dict[str, Any] | None
    modification_result: dict[str, Any] | None
    tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    budget_report: dict[str, Any] | None
    budget_validation: dict[str, Any] | None
    budget_alternatives: dict[str, Any] | None
    clarification_needed: bool
    clarification_reason: str | None
    missing_fields: list[str]

    # Identité du thread persistant (checkpointer LangGraph)
    thread_id: str | None
    user_id: int | None
    conversation_id: int | None
