"""Nœud de planification autonome : choisit les outils adaptés à la demande.

La sélection est déterministe et explicable : elle s'appuie sur l'intention,
les entités mémorisées et la nature de la demande (planification complète,
recherche simple, recherche multi-catégories ou modification d'itinéraire).
Cela évite des appels LLM inutiles tout en permettant à l'agent d'enchaîner
plusieurs outils dans un même tour.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from ai_agent.intent import extract_cuisine
from ai_agent.nodes.helpers import resolve_currency
from ai_agent.state import AgentState, Intent

_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "tourism": (
        "visiter",
        "voir",
        "musee",
        "monument",
        "attraction",
        "touristique",
        "que faire",
        "que voir",
        "choses a faire",
        "site",
        "jardin",
    ),
    "restaurants": (
        "restaurant",
        "resto",
        "manger",
        "diner",
        "dejeuner",
        "brunch",
        "cafe",
        "street food",
        "gastronomie",
        "cuisine",
    ),
    "accommodations": (
        "hotel",
        "hebergement",
        "auberge",
        "hostel",
        "riad",
        "camping",
        "dormir",
        "logement",
        "guest house",
        "guesthouse",
        "chambre d'hote",
    ),
    "activities": (
        "activite",
        "loisir",
        "sport",
        "excursion",
        "randonnee",
        "plongee",
        "atelier",
        "spectacle",
        "kayak",
        "surf",
        "parc d'attractions",
    ),
}

_INTENT_TO_CATEGORY: dict[Intent, str] = {
    Intent.TOURISM_SEARCH: "tourism",
    Intent.RESTAURANTS: "restaurants",
    Intent.ACCOMMODATIONS: "accommodations",
    Intent.ACTIVITIES: "activities",
}

_CATEGORY_TO_TOOL: dict[str, str] = {
    "tourism": "search_tourist_places",
    "restaurants": "search_restaurants",
    "accommodations": "search_accommodations",
    "activities": "search_activities",
}

_MODIFICATION_TARGET_TO_TOOL: dict[str, str] = {
    "place": "search_tourist_places",
    "restaurant": "search_restaurants",
    "accommodation": "search_accommodations",
    "activity": "search_activities",
}


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text or "")
    without_accents = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    return re.sub(r"\s+", " ", without_accents.lower()).strip()


def _requested_categories(query: str, primary: str | None) -> list[str]:
    normalized = _normalize(query)
    matched: list[str] = []
    for category, keywords in _CATEGORY_KEYWORDS.items():
        for keyword in keywords:
            pattern = rf"\b{re.escape(keyword)}(?:s|es)?\b"
            if re.search(pattern, normalized):
                matched.append(category)
                break

    ordered: list[str] = []
    if primary:
        ordered.append(primary)
    for category in matched:
        if category not in ordered:
            ordered.append(category)
    return ordered


def _search_call(
    tool: str,
    destination: str,
    **arguments: Any,
) -> dict[str, Any]:
    args: dict[str, Any] = {"destination": destination}
    args.update(
        {
            key: value
            for key, value in arguments.items()
            if value is not None
        }
    )
    return {"tool": tool, "args": args}


def _call_for_category(
    category: str,
    destination: str,
    *,
    query: str,
    entities: dict[str, Any],
    limit: int = 8,
) -> dict[str, Any]:
    tool = _CATEGORY_TO_TOOL[category]
    if category == "restaurants":
        return _search_call(
            tool,
            destination,
            cuisine=extract_cuisine(query),
            limit=limit,
        )
    if category == "activities":
        interests = entities.get("interests") or []
        return _search_call(
            tool,
            destination,
            interests=list(interests) if interests else None,
            limit=limit,
        )
    return _search_call(tool, destination, limit=limit)


def plan_tools_node(state: AgentState) -> dict[str, Any]:
    """Construit la file d'outils à exécuter pour répondre à la demande."""
    entities = state.get("entities") or {}
    if not isinstance(entities, dict):
        entities = {}
    intent = state.get("intent", Intent.GENERAL)
    if isinstance(intent, str):
        try:
            intent = Intent(intent)
        except ValueError:
            intent = Intent.GENERAL
    query = state.get("query") or ""
    destination = str(entities.get("destination") or "").strip()
    calls: list[dict[str, Any]] = []

    if not destination:
        return {
            "tool_calls": [],
            "steps": ["Planification: destination absente, aucun outil lancé"],
        }

    modification = state.get("modification")
    is_modification = isinstance(modification, dict) and bool(
        modification.get("action")
    )

    if is_modification:
        action = str(modification.get("action"))
        target = modification.get("target")
        tool = _MODIFICATION_TARGET_TO_TOOL.get(str(target))
        if action != "remove" and tool:
            args: dict[str, Any] = {"destination": destination}
            if tool == "search_restaurants" and modification.get("cuisine"):
                args["cuisine"] = modification["cuisine"]
            if tool == "search_activities":
                interests = entities.get("interests") or []
                if interests:
                    args["interests"] = list(interests)
            args["limit"] = 10
            calls.append({"tool": tool, "args": args})
    elif intent == Intent.TRIP_PLANNING:
        try:
            days = max(1, int(entities.get("duration_days") or 3))
        except (TypeError, ValueError):
            days = 3
        calls.extend(
            [
                _search_call(
                    "search_tourist_places",
                    destination,
                    limit=min(20, max(8, days * 2)),
                ),
                _search_call(
                    "search_restaurants",
                    destination,
                    cuisine=extract_cuisine(query),
                    limit=min(20, max(6, days * 2)),
                ),
                _search_call(
                    "search_accommodations",
                    destination,
                    limit=min(12, max(4, days)),
                ),
                _search_call(
                    "search_activities",
                    destination,
                    interests=list(entities.get("interests") or []) or None,
                    limit=min(20, max(6, days * 2)),
                ),
                _search_call(
                    "calculate_trip_budget",
                    destination,
                    days=days,
                    budget=entities.get("budget"),
                    currency=resolve_currency(entities.get("currency")),
                ),
            ]
        )
    elif intent == Intent.BUDGET:
        try:
            days = max(1, int(entities.get("duration_days") or 3))
        except (TypeError, ValueError):
            days = 3
        calls.extend(
            [
                _search_call("search_tourist_places", destination, limit=min(20, max(8, days * 2))),
                _search_call("search_restaurants", destination, cuisine=extract_cuisine(query), limit=min(20, max(6, days * 2))),
                _search_call("search_accommodations", destination, limit=min(12, max(4, days))),
                _search_call("search_activities", destination, interests=list(entities.get("interests") or []) or None, limit=min(20, max(6, days * 2))),
                _search_call(
                    "calculate_trip_budget",
                    destination,
                    days=days,
                    budget=entities.get("budget"),
                    currency=resolve_currency(entities.get("currency")),
                    check_in_date=entities.get("check_in_date"),
                    check_out_date=entities.get("check_out_date"),
                ),
            ]
        )
    elif intent in _INTENT_TO_CATEGORY:
        primary = _INTENT_TO_CATEGORY[intent]
        categories = _requested_categories(query, primary)
        if len(categories) == 1:
            categories = [primary]
        for category in categories:
            calls.append(
                _call_for_category(
                    category,
                    destination,
                    query=query,
                    entities=entities,
                )
            )

    planned_calls = [
        {
            "id": f"call-{index}",
            "tool": call["tool"],
            "args": call["args"],
            "status": "pending",
        }
        for index, call in enumerate(calls, start=1)
    ]
    names = ", ".join(call["tool"] for call in planned_calls)
    steps = [
        (
            f"Planification: {len(planned_calls)} outil(s) sélectionné(s)"
            + (f" — {names}" if names else "")
        )
    ]
    return {"tool_calls": planned_calls, "steps": steps}


def route_after_planning(state: AgentState) -> str:
    """Oriente vers l'exécution d'outils ou directement vers l'organisation."""
    calls = state.get("tool_calls") or []
    if any(call.get("status", "pending") == "pending" for call in calls):
        return "execute_tool"
    return "organize_results"
