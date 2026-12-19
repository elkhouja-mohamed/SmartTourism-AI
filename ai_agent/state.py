"""État partagé du graphe LangGraph et intentions reconnues."""

import operator
from enum import Enum
from typing import Annotated, Any, TypedDict


class Intent(str, Enum):
    """Intentions touristiques prises en charge par l'agent."""

    TOURISM_SEARCH = "tourism_search"
    TRIP_PLANNING = "trip_planning"
    RESTAURANTS = "restaurants"
    BUDGET = "budget"
    GENERAL = "general"


class AgentState(TypedDict, total=False):
    """État transmis entre les nœuds du graphe.

    `steps` accumule le journal des étapes exécutées (reducer `operator.add`)
    afin de pouvoir exposer la trace de raisonnement de l'agent.
    """

    query: str
    normalized_query: str
    language: str
    intent: Intent
    confidence: float
    analysis_source: str
    entities: dict[str, Any]
    places: list[dict[str, Any]]
    response: str
    error: str | None
    steps: Annotated[list[str], operator.add]
