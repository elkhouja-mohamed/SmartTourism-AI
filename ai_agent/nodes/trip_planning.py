"""Nœud de planification de séjour (itinéraire)."""

from typing import Any

from langchain_core.runnables import RunnableConfig

from ai_agent.context import format_history_context
from ai_agent.nodes.helpers import (
    append_sources,
    format_places_context,
    get_llm_from_config,
    invoke_llm_text,
)
from ai_agent.state import AgentState
from tools.tourism import find_tourism_places, places_to_dicts

_SYSTEM_PROMPT = """Tu es un agent planificateur de séjours touristiques.
Construis un itinéraire jour par jour, réaliste et structuré.
- Appuie-toi en priorité sur les lieux fournis (issus d'OpenStreetMap).
- Tu peux suggérer des temps de visite ou repas, sans inventer de lieux précis
  non listés.
- N'invente jamais les horaires, prix ou disponibilités absents du contexte.
- Adapte le rythme à la durée, aux centres d'intérêt et aux contraintes.
- Cite les liens de source fournis dans le contexte.
- Réponds dans la langue de la demande."""


def _fallback_itinerary(
    destination: str,
    days: int,
    places: list[dict[str, Any]],
) -> str:
    if not places:
        return (
            f"Je n'ai pas pu récupérer de lieux à {destination} pour construire "
            "l'itinéraire. Réessayez dans quelques instants."
        )
    per_day = max(1, len(places) // days)
    lines = [f"Programme indicatif de {days} jour(s) à {destination} :"]
    for day in range(1, days + 1):
        start = (day - 1) * per_day
        chunk = places[start : start + per_day]
        if not chunk:
            lines.append(f"Jour {day} : temps libre et découvertes personnelles.")
            continue
        names = ", ".join(place["name"] for place in chunk)
        lines.append(f"Jour {day} : {names}")
    return "\n".join(lines)


def trip_planning_node(
    state: AgentState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Prépare un itinéraire de séjour à partir des lieux touristiques."""
    entities = state.get("entities") or {}
    destination = entities.get("destination")
    duration = entities.get("duration_days")

    if not destination:
        return {
            "places": [],
            "response": (
                "Pour planifier votre séjour, précisez la destination et la durée "
                "(par exemple : « Planifie 3 jours à Marrakech »)."
            ),
            "steps": ["Planification: destination manquante"],
        }

    days = int(duration) if duration else 3
    places = places_to_dicts(find_tourism_places(destination, limit=max(8, days * 3)))
    steps = [
        (
            f"Planification de {days} jour(s) à {destination} "
            f"({len(places)} lieu(x) récupérés)"
        )
    ]

    llm = get_llm_from_config(config)
    context = format_places_context(places)
    interests = entities.get("interests") or []
    constraints = entities.get("constraints") or []
    human_prompt = (
        f"Destination: {destination}\n"
        f"Durée: {days} jour(s)\n"
        f"Centres d'intérêt: {', '.join(interests) if interests else 'non précisés'}\n"
        f"Contraintes: {', '.join(constraints) if constraints else 'aucune'}\n"
        f"Demande: {state.get('query')}\n"
        f"Historique récent:\n{format_history_context(state.get('history'))}\n"
        f"Lieux disponibles:\n{context}"
    )
    response = invoke_llm_text(
        llm,
        _SYSTEM_PROMPT,
        human_prompt,
        fallback=_fallback_itinerary(destination, days, places),
    )
    response = append_sources(response, places)
    steps.append("Itinéraire rédigé")
    return {"places": places, "response": response, "steps": steps}
