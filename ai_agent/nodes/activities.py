"""Nœud de recherche d'activités touristiques et de loisirs."""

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
from tools.search_tools import search_activities
from tools.tourism import places_to_dicts

_SYSTEM_PROMPT = """Tu es un agent touristique spécialisé activités et loisirs.
À partir des activités fournies (issues d'OpenStreetMap), propose une sélection
adaptée aux préférences, au budget et aux contraintes du voyageur.
- Utilise uniquement les activités listées, sans en inventer.
- Compare plusieurs activités (catégorie, description, localisation).
- N'invente jamais de tarif, d'horaire ou de disponibilité : si l'information
  n'est pas fournie, ne la fabrique pas.
- Cite les liens de source fournis dans le contexte.
- Réponds dans la langue de la demande."""


def _fallback_response(destination: str, places: list[dict[str, Any]]) -> str:
    lines = [f"Voici des activités à découvrir à {destination} :"]
    for place in places[:8]:
        info = place.get("category", "activité")
        if place.get("description"):
            info += f" — {place['description']}"
        if place.get("address"):
            info += f" — {place['address']}"
        if place.get("price"):
            info += f" — tarif indiqué : {place['price']}"
            if place.get("price_currency"):
                info += f" {place['price_currency']}"
        lines.append(f"• {place['name']} ({info})")
    return "\n".join(lines)


def activities_node(
    state: AgentState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Cherche des activités adaptées à la demande et formule une réponse."""
    entities = state.get("entities") or {}
    destination = entities.get("destination")

    if not destination:
        return {
            "places": [],
            "response": (
                "Pour proposer des activités, précisez la destination "
                "(par exemple : « Activités à faire à Marrakech »)."
            ),
            "steps": ["Recherche activités: destination manquante"],
        }

    interests = entities.get("interests") or []
    result = search_activities(
        destination,
        interests=interests,
        limit=8,
    )
    places = places_to_dicts(result.results)
    steps = [
        f"Recherche activités OpenStreetMap: {len(places)} à {destination}"
    ]
    if result.errors:
        steps.extend(f"Activités: {error}" for error in result.errors)

    if not places:
        reason = " ".join(result.errors) or "Aucun résultat disponible."
        response = (
            f"Je n'ai pas pu récupérer d'activités pour {destination}. {reason}"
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
        f"Centres d'intérêt: {', '.join(interests) if interests else 'non précisés'}\n"
        f"Budget mentionné: {budget if budget is not None else 'non précisé'} {currency}\n"
        f"Contraintes: {', '.join(constraints) if constraints else 'aucune'}\n"
        f"Historique récent:\n{format_history_context(state.get('history'))}\n"
        f"Activités disponibles:\n{context}"
    )
    response = invoke_llm_text(
        llm,
        _SYSTEM_PROMPT,
        human_prompt,
        fallback=_fallback_response(destination, places),
    )
    response = append_sources(response, places)
    steps.append("Recommandations d'activités formulées")
    return {"places": places, "response": response, "steps": steps}
