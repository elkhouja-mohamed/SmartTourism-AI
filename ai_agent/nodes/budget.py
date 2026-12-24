"""Nœud d'estimation et de conseil budgétaire."""

from typing import Any

from langchain_core.runnables import RunnableConfig

from ai_agent.context import format_history_context
from ai_agent.nodes.helpers import (
    get_llm_from_config,
    invoke_llm_text,
    resolve_currency,
)
from ai_agent.state import AgentState

_SYSTEM_PROMPT = """Tu es un agent d'estimation budgétaire pour voyages.
Donne une estimation structurée (hébergement, repas, activités, transport
local) en précisant qu'il s'agit d'ordres de grandeur indicatifs, sans prix
temps réel. Tiens compte de la destination, de la durée, du budget fourni et
des contraintes. Réponds dans la langue de la demande."""


def _fallback_budget(
    destination: str,
    days: int,
    budget: float | None,
    currency: str,
) -> str:
    daily_lodging = 60.0
    daily_food = 30.0
    daily_activities = 20.0
    daily_total = daily_lodging + daily_food + daily_activities
    total = daily_total * days
    lines = [
        f"Estimation indicative pour {days} jour(s) à {destination} ({currency}) :",
        f"• Hébergement : {daily_lodging * days:.0f}",
        f"• Repas : {daily_food * days:.0f}",
        f"• Activités : {daily_activities * days:.0f}",
        f"• Total estimé : {total:.0f}",
        "Ces montants sont des ordres de grandeur, hors transport international.",
    ]
    if budget is not None:
        if budget >= total:
            lines.append(f"Votre budget de {budget:.0f} {currency} couvre cette estimation.")
        else:
            lines.append(
                f"Votre budget de {budget:.0f} {currency} est inférieur à l'estimation : "
                "privilégiez un hébergement économique ou réduisez la durée."
            )
    return "\n".join(lines)


def budget_node(
    state: AgentState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Estime un budget de voyage à partir des entités extraites."""
    entities = state.get("entities") or {}
    destination = entities.get("destination")
    duration = entities.get("duration_days")
    budget = entities.get("budget")
    currency = resolve_currency(entities.get("currency"))

    if not destination:
        return {
            "response": (
                "Pour estimer votre budget, indiquez la destination, la durée et "
                "éventuellement le montant envisagé."
            ),
            "steps": ["Budget: destination manquante"],
        }

    days = int(duration) if duration else 3
    steps = [
        f"Estimation budgétaire pour {days} jour(s) à {destination}"
    ]

    llm = get_llm_from_config(config)
    constraints = entities.get("constraints") or []
    human_prompt = (
        f"Destination: {destination}\n"
        f"Durée: {days} jour(s)\n"
        f"Budget mentionné: {budget if budget is not None else 'non précisé'} {currency}\n"
        f"Contraintes: {', '.join(constraints) if constraints else 'aucune'}\n"
        f"Demande: {state.get('query')}\n"
        f"Historique récent:\n{format_history_context(state.get('history'))}"
    )
    response = invoke_llm_text(
        llm,
        _SYSTEM_PROMPT,
        human_prompt,
        fallback=_fallback_budget(destination, days, budget, currency),
    )
    steps.append("Estimation budgétaire formulée")
    return {"response": response, "steps": steps}
