"""Nœud de recherche touristique (lieux à visiter)."""

from typing import Any

from langchain_core.runnables import RunnableConfig

from ai_agent.context import format_history_context
from ai_agent.nodes.helpers import (
    append_sources,
    format_place_entry,
    format_places_context,
    get_llm_from_config,
    invoke_llm_text,
)
from ai_agent.state import AgentState
from tools.tourism import find_tourism_places, places_to_dicts

_SYSTEM_PROMPT = """Tu es un agent touristique. À partir des lieux fournis
(issus d'OpenStreetMap), rédige une réponse concise et utile pour le voyageur.
- Utilise uniquement les lieux listés, sans en inventer.
- Présente 5 à 8 lieux maximum avec une courte phrase de description.
- Pour chaque lieu, indique le nom, la catégorie, une adresse simplifiée et
  les coordonnées GPS lorsqu'elles sont disponibles.
- N'affiche pas les longs libellés administratifs OSM.
- Compare brièvement les options (catégorie, localisation) pour aider au choix.
- N'invente jamais les horaires, prix ou disponibilités absents du contexte.
- Cite les liens de source fournis dans le contexte.
- Réponds dans la langue de la demande."""


def _fallback_response(
    destination: str,
    places: list[dict[str, Any]],
    language: str = "fr",
) -> str:
    lines = [f"Voici quelques lieux touristiques à découvrir à {destination} :", ""]
    for index, place in enumerate(places[:8], start=1):
        lines.append(format_place_entry(index, place, language))
        lines.append("")
    return "\n".join(lines).rstrip()


def tourism_search_node(
    state: AgentState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Cherche les lieux touristiques de la destination et formule une réponse."""
    entities = state.get("entities") or {}
    destination = entities.get("destination")

    if not destination:
        return {
            "places": [],
            "response": (
                "Pour rechercher des lieux touristiques, précisez la destination "
                "(par exemple : « Que visiter à Paris ? »)."
            ),
            "steps": ["Recherche touristique: destination manquante"],
        }

    places = places_to_dicts(find_tourism_places(destination, limit=8))
    steps = [f"Recherche OpenStreetMap: {len(places)} lieu(x) à {destination}"]

    if not places:
        response = (
            f"Je n'ai pas pu récupérer de lieux touristiques pour {destination} "
            "depuis OpenStreetMap pour le moment. Réessayez dans quelques instants."
        )
        return {"places": [], "response": response, "steps": steps}

    llm = get_llm_from_config(config)
    context = format_places_context(places)
    human_prompt = (
        f"Destination: {destination}\n"
        f"Demande: {state.get('query')}\n"
        f"Historique récent:\n{format_history_context(state.get('history'))}\n"
        f"Lieux disponibles:\n{context}"
    )
    response = invoke_llm_text(
        llm,
        _SYSTEM_PROMPT,
        human_prompt,
        fallback=_fallback_response(
            destination,
            places,
            str(state.get("language") or "fr"),
        ),
    )
    response = append_sources(response, places)
    steps.append("Réponse touristique formulée")
    return {"places": places, "response": response, "steps": steps}
