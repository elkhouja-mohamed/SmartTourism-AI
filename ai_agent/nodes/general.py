"""Nœud général : accueil et demandes hors périmètre touristique."""

from typing import Any

from ai_agent.nodes.helpers import record_exchange
from ai_agent.state import AgentState

_SCOPE_MESSAGE = (
    "Je suis un agent intelligent de planification touristique. Je peux vous aider à :\n"
    "• rechercher des lieux à visiter (tourism_search) ;\n"
    "• planifier un itinéraire de séjour (trip_planning) ;\n"
    "• trouver des restaurants et cafés (restaurants) ;\n"
    "• trouver des hébergements (accommodations) ;\n"
    "• proposer des activités et loisirs (activities) ;\n"
    "• estimer un budget de voyage (budget).\n\n"
    "Essayez par exemple : « Que visiter à Paris ? », "
    "« Hôtels à Marrakech », « Activités à faire à Lyon » ou "
    "« Où manger à Lyon ? »."
)


def general_node(state: AgentState) -> dict[str, Any]:
    """Répond aux salutations et oriente les demandes trop vagues."""
    history = record_exchange(
        state.get("history"),
        state.get("query") or "",
        _SCOPE_MESSAGE,
    )
    return {
        "response": _SCOPE_MESSAGE,
        "places": [],
        "history": history,
        "steps": ["Demande générale: présentation du périmètre de l'agent"],
    }
