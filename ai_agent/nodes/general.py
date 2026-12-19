"""Nœud général : accueil et demandes hors périmètre touristique."""

from typing import Any

from ai_agent.state import AgentState

_SCOPE_MESSAGE = (
    "Je suis un agent intelligent de planification touristique. Je peux vous aider à :\n"
    "• rechercher des lieux à visiter (tourism_search) ;\n"
    "• planifier un itinéraire de séjour (trip_planning) ;\n"
    "• trouver des restaurants et cafés (restaurants) ;\n"
    "• estimer un budget de voyage (budget).\n\n"
    "Essayez par exemple : « Que visiter à Paris ? », "
    "« Planifie 3 jours à Marrakech » ou « Où manger à Lyon ? »."
)


def general_node(state: AgentState) -> dict[str, Any]:
    """Répond aux salutations et oriente les demandes trop vagues."""
    return {
        "response": _SCOPE_MESSAGE,
        "steps": ["Demande générale: présentation du périmètre de l'agent"],
    }
