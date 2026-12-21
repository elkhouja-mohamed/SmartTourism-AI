"""Nœud de clarification : demande les informations manquantes sans deviner.

L'agent s'arrête avant tout appel réseau/outil lorsqu'une information
indispensable manque (destination, programme existant, jour ou élément à
modifier). La réponse pose une question précise et l'échange est ajouté à
l'historique persistant.
"""

from __future__ import annotations

from typing import Any

from ai_agent.nodes.helpers import record_exchange
from ai_agent.state import AgentState, Intent

_MISSING_DESTINATION = (
    "Pour poursuivre, précisez la destination de votre demande "
    "(par exemple : « Hôtels à Marrakech » ou « Que visiter à Paris ? »)."
)

_NO_PROGRAM = (
    "Je n'ai pas encore de programme enregistré dans cette conversation. "
    "Demandez d'abord la planification d'un séjour, puis indiquez la "
    "modification souhaitée (par exemple : « Remplace le restaurant du "
    "deuxième jour »)."
)

_MISSING_TARGET = (
    "Que souhaitez-vous modifier dans votre programme : le restaurant, "
    "l'hébergement, l'activité ou un lieu ?"
)


def _clarification_response(state: AgentState) -> str:
    reason = state.get("clarification_reason")
    entities = state.get("entities") or {}
    program = state.get("program")

    if reason == "missing_destination":
        return _MISSING_DESTINATION
    if reason == "no_program":
        return _NO_PROGRAM
    if reason == "missing_modification_target":
        return _MISSING_TARGET
    if reason == "missing_modification_day":
        return (
            "Pour quel jour souhaitez-vous cette modification ? "
            "Précisez par exemple « le restaurant du jour 2 »."
        )
    if reason == "modification_day_out_of_range":
        days = None
        if isinstance(program, dict):
            days = program.get("days") or len(program.get("items") or [])
        if not days and isinstance(entities, dict):
            days = entities.get("duration_days")
        if days:
            return (
                "Le jour demandé dépasse la durée du programme enregistré "
                f"({int(days)} jour(s)). Indiquez un jour entre 1 et {int(days)}."
            )
        return (
            "Le jour demandé est invalide pour le programme enregistré. "
            "Indiquez un jour existant du programme."
        )

    intent = state.get("intent", Intent.GENERAL)
    if isinstance(intent, Intent) and intent == Intent.BUDGET:
        return (
            "Pour estimer le budget, précisez la destination et la durée du "
            "séjour, ainsi que le montant et la devise souhaités si besoin."
        )
    return (
        "Il me manque une précision pour répondre précisément. "
        "Indiquez la destination, la durée et le budget souhaités."
    )


def clarification_node(state: AgentState) -> dict[str, Any]:
    """Formule une question ciblée et conserve l'échange dans l'historique."""
    response = _clarification_response(state)
    history = record_exchange(
        state.get("history"),
        state.get("query") or "",
        response,
    )
    missing = state.get("missing_fields") or []
    details = f" ({', '.join(str(item) for item in missing)})" if missing else ""
    return {
        "response": response,
        "places": [],
        "tool_calls": [],
        "tool_results": [],
        "history": history,
        "steps": [
            "Clarification nécessaire" + details,
        ],
    }
