"""Nœud d'exécution d'un outil choisi par le planificateur.

Le nœud exécute un seul appel en attente à la fois ; l'arête conditionnelle du
graphe le reboucle tant qu'il reste des outils à appeler. Chaque résultat est
normalisé au format JSON commun (`ToolResult` / `BudgetResult`) et conservé
dans l'état pour l'organisation de la réponse finale.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from loguru import logger

from ai_agent.nodes import accommodations as accommodations_node
from ai_agent.nodes import activities as activities_node
from ai_agent.nodes import restaurants as restaurants_node
from ai_agent.nodes import tourism_search as tourism_search_node
from ai_agent.nodes import trip_planning as trip_planning_node
from ai_agent.state import AgentState
from tools import search_tools
from tools.budget import calculate_trip_budget
from tools.tavily_search import enrich_places_with_tavily, search_web

# Alias publics conservés pour les intégrations qui remplacent directement un
# outil dans ce module ; les attributs du module `tools.search_tools` restent
# également pris en compte dynamiquement.
search_accommodations = search_tools.search_accommodations
search_activities = search_tools.search_activities
search_restaurants = search_tools.search_restaurants
search_tourist_places = search_tools.search_tourist_places
_ORIGINAL_SEARCH_TOOLS = {
    "search_accommodations": search_accommodations,
    "search_activities": search_activities,
    "search_restaurants": search_restaurants,
    "search_tourist_places": search_tourist_places,
}


def _resolve_search_tool(name: str):
    local = globals().get(name)
    original = _ORIGINAL_SEARCH_TOOLS[name]
    if local is not None and local is not original:
        return local
    return getattr(search_tools, name)


SEARCH_TOOL_NAMES = {
    "search_tourist_places",
    "search_restaurants",
    "search_accommodations",
    "search_activities",
}

_WEB_FALLBACK_TOPICS = {
    "search_tourist_places": {
        "fr": "lieux touristiques, monuments et attractions à visiter",
        "en": "tourist places, landmarks, and attractions to visit",
        "ar": "الأماكن السياحية والمعالم والأنشطة التي يمكن زيارتها",
    },
    "search_restaurants": {
        "fr": "restaurants, cafés et spécialités locales",
        "en": "restaurants, cafes, and local food",
        "ar": "المطاعم والمقاهي والأطباق المحلية",
    },
    "search_accommodations": {
        "fr": "hébergements et hôtels",
        "en": "accommodation and hotels",
        "ar": "أماكن الإقامة والفنادق",
    },
    "search_activities": {
        "fr": "activités touristiques et loisirs",
        "en": "tourist activities and things to do",
        "ar": "الأنشطة السياحية والترفيهية",
    },
}

# Références d'origine conservées pour rester compatible avec les tests ou
# intégrations qui remplacent les collecteurs historiques dans les nœuds.
_ORIGINAL_TOURISM_FINDER = tourism_search_node.find_tourism_places
_ORIGINAL_PLANNING_FINDER = trip_planning_node.find_tourism_places
_ORIGINAL_RESTAURANT_FINDER = restaurants_node.find_restaurants
_ORIGINAL_ACCOMMODATION_SEARCH = accommodations_node.search_accommodations
_ORIGINAL_ACTIVITY_SEARCH = activities_node.search_activities


def _place_dict(place: Any) -> dict[str, Any]:
    if hasattr(place, "model_dump"):
        return place.model_dump(mode="json")
    if isinstance(place, dict):
        return place
    return {}


def _result_from_places(
    tool: str,
    destination: str,
    places: Any,
) -> dict[str, Any]:
    if hasattr(places, "as_dict"):
        return places.as_dict()
    if isinstance(places, dict):
        return places
    results = [_place_dict(place) for place in (places or [])]
    sources: list[dict[str, Any]] = []
    for place in results:
        url = place.get("source_url")
        if not url:
            continue
        if any(source.get("url") == url for source in sources):
            continue
        sources.append(
            {
                "name": place.get("source_name")
                or place.get("source")
                or "OpenStreetMap",
                "url": url,
            }
        )
    return {
        "tool": tool,
        "destination": destination,
        "retrieved_at": datetime.now(UTC).isoformat(),
        "status": "ok" if results else "empty",
        "count": len(results),
        "results": results,
        "sources": sources,
        "errors": [] if results else ["Aucun résultat disponible."],
    }


def _legacy_places_execution(
    tool: str,
    args: dict[str, Any],
) -> dict[str, Any] | None:
    """Réutilise un collecteur historique remplacé (tests/intégrations)."""
    destination = str(args.get("destination") or "")
    call_args = {key: value for key, value in args.items() if key != "destination"}

    if tool == "search_tourist_places":
        if tourism_search_node.find_tourism_places is not _ORIGINAL_TOURISM_FINDER:
            places = tourism_search_node.find_tourism_places(destination, **call_args)
            return _result_from_places(tool, destination, places)
        if trip_planning_node.find_tourism_places is not _ORIGINAL_PLANNING_FINDER:
            places = trip_planning_node.find_tourism_places(destination, **call_args)
            return _result_from_places(tool, destination, places)
    elif tool == "search_restaurants":
        if restaurants_node.find_restaurants is not _ORIGINAL_RESTAURANT_FINDER:
            places = restaurants_node.find_restaurants(destination, **call_args)
            return _result_from_places(tool, destination, places)
    elif tool == "search_accommodations":
        if (
            accommodations_node.search_accommodations
            is not _ORIGINAL_ACCOMMODATION_SEARCH
        ):
            places = accommodations_node.search_accommodations(
                destination,
                **call_args,
            )
            return _result_from_places(tool, destination, places)
    elif (
        tool == "search_activities"
        and activities_node.search_activities is not _ORIGINAL_ACTIVITY_SEARCH
    ):
        places = activities_node.search_activities(destination, **call_args)
        return _result_from_places(tool, destination, places)
    return None


def _search_items(tool_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for result in tool_results:
        if result.get("tool") not in SEARCH_TOOL_NAMES:
            continue
        for place in result.get("results") or []:
            if not isinstance(place, dict):
                continue
            items.append(
                {
                    key: place.get(key)
                    for key in (
                        "name",
                        "category",
                        "price",
                        "price_currency",
                        "source_url",
                        "source_name",
                        "price_source",
                        "price_source_name",
                        "price_source_url",
                        "price_retrieved_at",
                        "price_reliability",
                        "price_validation_status",
                        "price_evidence",
                        "price_unit",
                        "price_quantity",
                    )
                }
            )
    return items


def _execute_budget(
    args: dict[str, Any],
    tool_results: list[dict[str, Any]],
) -> dict[str, Any]:
    budget_args = dict(args)
    destination = str(budget_args.pop("destination", "") or "")
    if not budget_args.get("items"):
        items = _search_items(tool_results)
        if items:
            budget_args["items"] = items
    try:
        result = calculate_trip_budget(destination, **budget_args)
    except TypeError:
        # Compatibilité avec un faux outil injecté en test.
        result = calculate_trip_budget(**args)
    if hasattr(result, "as_dict"):
        return result.as_dict()
    if isinstance(result, dict):
        return result
    return {
        "tool": "calculate_trip_budget",
        "destination": destination,
        "status": "ok",
        "result": result,
        "errors": [],
    }


def _execute_tool_call(
    tool: str,
    args: dict[str, Any],
    tool_results: list[dict[str, Any]],
) -> dict[str, Any]:
    if tool == "calculate_trip_budget":
        return _execute_budget(args, tool_results)

    legacy = _legacy_places_execution(tool, args)
    if legacy is not None:
        return legacy

    if tool == "search_tourist_places":
        return _result_from_places(tool, args.get("destination", ""), search_tourist_places(**args))
    if tool == "search_restaurants":
        return _result_from_places(tool, args.get("destination", ""), search_restaurants(**args))
    if tool == "search_accommodations":
        return _result_from_places(tool, args.get("destination", ""), search_accommodations(**args))
    if tool == "search_activities":
        return _result_from_places(tool, args.get("destination", ""), search_activities(**args))
    raise ValueError(f"Outil inconnu : {tool!r}")


def _web_fallback_query(
    tool: str,
    destination: str,
    state: AgentState,
) -> str:
    language = str(state.get("language") or "fr")
    topics = _WEB_FALLBACK_TOPICS[tool]
    locale = "ar" if language == "darija" else language
    topic = topics.get(locale, topics["fr"])
    query = str(state.get("query") or "").strip()
    source_hint = {
        "en": "Prefer official tourism boards and primary sources",
        "ar": "يفضل استخدام المواقع الرسمية والمصادر الأساسية",
    }.get(
        locale,
        "Privilégier les offices de tourisme et les sources officielles",
    )
    if language == "en":
        return (
            f"{topic} in {destination}, Morocco. User request and preferences: "
            f"{query[:400]}. {source_hint}."
        )
    if locale == "ar":
        return (
            f"{topic} في {destination}، المغرب. طلب المستخدم وتفضيلاته: "
            f"{query[:400]}. {source_hint}."
        )
    return (
        f"{topic} à {destination}, Maroc. "
        f"Demande et préférences : {query[:400]}. {source_hint}."
    )


def execute_tool_node(state: AgentState) -> dict[str, Any]:
    """Exécute le prochain outil en attente et accumule son résultat."""
    calls = [dict(call) for call in (state.get("tool_calls") or [])]
    pending_index = next(
        (
            index
            for index, call in enumerate(calls)
            if call.get("status", "pending") == "pending"
        ),
        None,
    )
    if pending_index is None:
        return {"steps": ["Exécution: aucun outil en attente"]}

    call = calls[pending_index]
    tool = str(call.get("tool") or "")
    args = dict(call.get("args") or {})
    destination = str(args.get("destination") or "")
    previous_results = list(state.get("tool_results") or [])

    try:
        result = _execute_tool_call(tool, args, previous_results)
    except Exception as exc:  # noqa: BLE001 - l'agent ne doit jamais planter
        logger.warning("Échec de l'outil {}: {}", tool, exc)
        result = {
            "tool": tool,
            "destination": destination,
            "retrieved_at": datetime.now(UTC).isoformat(),
            "status": "error",
            "count": 0,
            "results": [],
            "sources": [],
            "errors": [str(exc)],
        }

    if tool in SEARCH_TOOL_NAMES:
        if result.get("results"):
            category = {
                "search_tourist_places": "tourism",
                "search_restaurants": "restaurants",
                "search_accommodations": "accommodations",
                "search_activities": "activities",
            }[tool]
            entities = state.get("entities") or {}
            preferences = " ; ".join(
                str(value)
                for value in (
                    state.get("query"),
                    args.get("cuisine"),
                    ", ".join(
                        str(item) for item in (args.get("interests") or [])
                    ),
                    ", ".join(
                        str(item)
                        for item in (entities.get("constraints") or [])
                    ),
                )
                if value
            )
            try:
                tavily_result = enrich_places_with_tavily(
                    result.get("results") or [],
                    category=category,
                    destination=destination,
                    preferences=preferences,
                    currency=entities.get("currency"),
                    check_in_date=entities.get("check_in_date"),
                    check_out_date=entities.get("check_out_date"),
                    adults=entities.get("adults"),
                )
            except Exception as exc:  # noqa: BLE001 - les résultats OSM restent valides
                logger.warning(
                    "Enrichissement Tavily ignoré pour {}: {}",
                    tool,
                    exc,
                )
                tavily_result = {
                    "status": "error",
                    "results": [],
                    "errors": ["Enrichissement Web indisponible."],
                }
            result["tavily_search"] = tavily_result
        else:
            web_query = _web_fallback_query(tool, destination, state)
            try:
                tavily_result = search_web(web_query, max_results=6)
            except Exception as exc:  # noqa: BLE001 - le résultat local reste disponible
                logger.warning(
                    "Recherche Web de repli indisponible pour {}: {}",
                    tool,
                    exc,
                )
                tavily_result = {
                    "status": "error",
                    "query": web_query,
                    "results": [],
                    "errors": ["Recherche Web de repli indisponible."],
                }
            result["tavily_search"] = tavily_result
            result["web_fallback"] = {
                "provider": "Tavily",
                "query": web_query,
            }

    calls[pending_index]["status"] = "done"
    calls[pending_index]["result_status"] = result.get("status", "ok")
    results = [*previous_results, result]

    if tool in SEARCH_TOOL_NAMES:
        count = result.get("count")
        if count is None:
            count = len(result.get("results") or [])
        step = (
            f"Recherche OpenStreetMap ({tool}): {count} résultat(s) "
            f"à {destination}"
        )
        errors = result.get("errors") or []
        if result.get("status") == "error" and errors:
            step += f" — {errors[0]}"
        if result.get("web_fallback"):
            web_count = len(
                (result.get("tavily_search") or {}).get("results") or []
            )
            step += f" — recherche Web Tavily: {web_count} résultat(s)"
    else:
        step = f"Outil {tool} exécuté (statut: {result.get('status', 'ok')})"
        errors = result.get("errors") or []
        if errors:
            step += f" — {errors[0]}"

    return {
        "tool_calls": calls,
        "tool_results": results,
        "steps": [step],
    }


def route_after_tool(state: AgentState) -> str:
    """Reboucle vers l'outil suivant ou passe à l'organisation des résultats."""
    calls = state.get("tool_calls") or []
    if any(call.get("status", "pending") == "pending" for call in calls):
        return "execute_tool"
    return "organize_results"
