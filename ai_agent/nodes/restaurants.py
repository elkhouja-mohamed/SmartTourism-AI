"""Nœud de recherche de restaurants."""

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
from tools.tourism import find_restaurants, places_to_dicts

_SYSTEM_PROMPT = """Tu es un agent touristique spécialisé gastronomie.
À partir des restaurants et cafés fournis (issus d'OpenStreetMap), rédige une
réponse concise pour le voyageur.
- Utilise uniquement les lieux listés, sans en inventer.
- Mentionne la catégorie et la cuisine quand elles sont connues.
- Compare plusieurs adresses (catégorie, cuisine, prix uniquement s'il est
  explicitement fourni) pour aider au choix.
- Tiens compte des contraintes éventuelles (petit budget, végétarien...).
- N'invente jamais les horaires, prix ou disponibilités absents du contexte.
- Cite les liens de source fournis dans le contexte.
- Réponds dans la langue de la demande."""


def _fallback_response(destination: str, places: list[dict[str, Any]]) -> str:
    lines = [f"Voici des adresses pour manger à {destination} :"]
    for place in places[:8]:
        info = place.get("category", "restaurant")
        if place.get("cuisine"):
            info += f", cuisine {place['cuisine']}"
        lines.append(f"• {place['name']} ({info})")
    return "\n".join(lines)


def restaurant_node(
    state: AgentState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Cherche des restaurants autour de la destination."""
    entities = state.get("entities") or {}
    destination = entities.get("destination")

    if not destination:
        return {
            "places": [],
            "response": (
                "Pour vous recommander des restaurants, indiquez la ville "
                "(par exemple : « Où manger à Lyon ? »)."
            ),
            "steps": ["Recherche restaurants: destination manquante"],
        }

    places = places_to_dicts(find_restaurants(destination, limit=8))
    steps = [f"Recherche restaurants OpenStreetMap: {len(places)} à {destination}"]

    if not places:
        response = (
            f"Je n'ai pas trouvé de restaurants à {destination} via OpenStreetMap "
            "pour le moment. Réessayez dans quelques instants."
        )
        return {"places": [], "response": response, "steps": steps}

    llm = get_llm_from_config(config)
    context = format_places_context(places)
    constraints = entities.get("constraints") or []
    human_prompt = (
        f"Destination: {destination}\n"
        f"Demande: {state.get('query')}\n"
        f"Contraintes: {', '.join(constraints) if constraints else 'aucune'}\n"
        f"Historique récent:\n{format_history_context(state.get('history'))}\n"
        f"Restaurants disponibles:\n{context}"
    )
    response = invoke_llm_text(
        llm,
        _SYSTEM_PROMPT,
        human_prompt,
        fallback=_fallback_response(destination, places),
    )
    response = append_sources(response, places)
    steps.append("Recommandations restaurants formulées")
    return {"places": places, "response": response, "steps": steps}
