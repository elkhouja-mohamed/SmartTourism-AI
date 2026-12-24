"""Nœud de recherche d'hébergements touristiques."""

from typing import Any

from langchain_core.runnables import RunnableConfig

from ai_agent.context import format_history_context
from ai_agent.nodes.helpers import (
    append_sources,
    format_places_context,
    get_llm_from_config,
    invoke_llm_text,
    resolve_currency,
)
from ai_agent.state import AgentState
from tools.search_tools import search_accommodations
from tools.tourism import places_to_dicts

_SYSTEM_PROMPT = """Tu es un agent touristique spécialisé hébergements.
À partir des hébergements fournis (issus d'OpenStreetMap), rédige une réponse
concise pour le voyageur.
- Utilise uniquement les hébergements listés, sans en inventer.
- Compare plusieurs options (catégorie, localisation, prix uniquement s'il est
  explicitement fourni).
- N'invente jamais de prix, de disponibilité, de confort ou de service absent.
- Si un prix ou une disponibilité n'est pas fourni, indique simplement que
  l'information n'est pas disponible dans la source.
- Tiens compte du budget et des contraintes de l'utilisateur s'ils sont fournis.
- Cite les liens de source fournis dans le contexte.
- Réponds dans la langue de la demande."""


def _fallback_response(destination: str, places: list[dict[str, Any]]) -> str:
    lines = [f"Voici des hébergements trouvés à {destination} :"]
    for place in places[:8]:
        info = place.get("category", "hébergement")
        if place.get("address"):
            info += f" — {place['address']}"
        if place.get("price"):
            info += f" — prix indiqué : {place['price']}"
            if place.get("price_currency"):
                info += f" {place['price_currency']}"
        if place.get("availability"):
            info += f" — disponibilité indiquée : {place['availability']}"
        lines.append(f"• {place['name']} ({info})")
    lines.append(
        "\nLes prix et disponibilités ne sont affichés que lorsqu'ils sont "
        "explicitement renseignés dans OpenStreetMap."
    )
    return "\n".join(lines)


def accommodations_node(
    state: AgentState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Cherche des hébergements autour de la destination et formule une réponse."""
    entities = state.get("entities") or {}
    destination = entities.get("destination")

    if not destination:
        return {
            "places": [],
            "response": (
                "Pour rechercher un hébergement, précisez la destination "
                "(par exemple : « Hôtels à Marrakech »)."
            ),
            "steps": ["Recherche hébergements: destination manquante"],
        }

    result = search_accommodations(destination, limit=8)
    places = places_to_dicts(result.results)
    steps = [
        f"Recherche hébergements OpenStreetMap: {len(places)} à {destination}"
    ]
    if result.errors:
        steps.extend(f"Hébergements: {error}" for error in result.errors)

    if not places:
        reason = " ".join(result.errors) or "Aucun résultat disponible."
        response = (
            f"Je n'ai pas pu récupérer d'hébergements pour {destination}. "
            f"{reason}"
        )
        return {"places": [], "response": response, "steps": steps}

    llm = get_llm_from_config(config)
    context = format_places_context(places)
    constraints = entities.get("constraints") or []
    budget = entities.get("budget")
    currency = resolve_currency(entities.get("currency"))
    human_prompt = (
        f"Destination: {destination}\n"
        f"Demande: {state.get('query')}\n"
        f"Budget mentionné: {budget if budget is not None else 'non précisé'} {currency}\n"
        f"Contraintes: {', '.join(constraints) if constraints else 'aucune'}\n"
        f"Historique récent:\n{format_history_context(state.get('history'))}\n"
        f"Hébergements disponibles:\n{context}"
    )
    response = invoke_llm_text(
        llm,
        _SYSTEM_PROMPT,
        human_prompt,
        fallback=_fallback_response(destination, places),
    )
    response = append_sources(response, places)
    steps.append("Recommandations d'hébergement formulées")
    return {"places": places, "response": response, "steps": steps}
