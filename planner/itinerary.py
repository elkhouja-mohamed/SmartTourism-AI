"""Construction d'itinéraires journaliers avec organisation spatiale et trajets."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from copy import deepcopy
from datetime import UTC, datetime
from math import asin, ceil, cos, radians, sin, sqrt
from typing import Any

from backend.core.config import get_settings
from tools import routing, tariffs
from tools.budget import normalize_currency


def haversine_km(first: dict[str, Any], second: dict[str, Any]) -> float:
    """Calcule une distance approximative entre deux lieux."""
    try:
        lat1 = float(first["latitude"])
        lon1 = float(first["longitude"])
        lat2 = float(second["latitude"])
        lon2 = float(second["longitude"])
    except (KeyError, TypeError, ValueError):
        return float("inf")

    lat1, lon1, lat2, lon2 = map(radians, (lat1, lon1, lat2, lon2))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    value = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 6371.0 * 2 * asin(sqrt(min(1.0, value)))


def sort_by_distance(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Trie une liste avec une heuristique du plus proche voisin."""
    remaining = [dict(item) for item in items if isinstance(item, dict)]
    ordered: list[dict[str, Any]] = []

    while remaining:
        if not ordered:
            with_coordinates = [
                item for item in remaining
                if item.get("latitude") is not None and item.get("longitude") is not None
            ]
            current = (with_coordinates or remaining).pop(0)
            if current in remaining:
                remaining.remove(current)
        else:
            current = min(remaining, key=lambda item: haversine_km(ordered[-1], item))
            remaining.remove(current)
        ordered.append(current)

    return ordered


def _has_coordinates(place: dict[str, Any]) -> bool:
    try:
        float(place.get("latitude"))
        float(place.get("longitude"))
    except (TypeError, ValueError):
        return False
    return True


def _append_stop(stops: list[dict[str, Any]], place: Any) -> None:
    if not isinstance(place, dict) or not place.get("name"):
        return
    if not _has_coordinates(place):
        return
    key = (
        place.get("name"),
        round(float(place["latitude"]), 5),
        round(float(place["longitude"]), 5),
    )
    if stops:
        previous = stops[-1]
        previous_key = (
            previous.get("name"),
            round(float(previous["latitude"]), 5),
            round(float(previous["longitude"]), 5),
        )
        if key == previous_key:
            return
    stops.append(place)


def day_stops(day: dict[str, Any]) -> list[dict[str, Any]]:
    """Retourne la suite ordonnée des étapes géolocalisées d'une journée."""
    stops: list[dict[str, Any]] = []
    for place in day.get("places") or []:
        _append_stop(stops, place)
    for key in ("restaurant", "activity", "accommodation"):
        _append_stop(stops, day.get(key))
    return stops


def _format_price(value: float, currency: str) -> str:
    return f"{value:g} {currency}"


def _transport_items(
    day_number: int,
    legs: list[dict[str, Any]],
    *,
    destination: str,
    currency: str,
    check_in_date: str | None = None,
    check_out_date: str | None = None,
    adults: int = 1,
) -> list[dict[str, Any]]:
    if not legs:
        return []
    if all(
        str(leg.get("mode") or "").strip().lower() == "foot"
        for leg in legs
    ):
        distance = sum(float(leg.get("distance_km") or 0.0) for leg in legs)
        duration = sum(float(leg.get("duration_minutes") or 0.0) for leg in legs)
        return [
            {
                "name": f"Transport jour {day_number} (à pied)",
                "category": "transport",
                "price": "Gratuit",
                "price_currency": currency,
                "price_source": "free_mode",
                "price_source_name": "Déplacement à pied",
                "price_source_url": None,
                "price_reliability": "free_mode",
                "price_retrieved_at": legs[0].get("retrieved_at"),
                "distance_km": round(distance, 3),
                "duration_minutes": round(duration, 1),
                "note": "Trajet à pied : sans frais de transport.",
            }
        ]

    items: list[dict[str, Any]] = []
    for leg in legs:
        from_name = leg.get("from_name") or "étape"
        to_name = leg.get("to_name") or "étape"
        name = f"Transport jour {day_number} : {from_name} → {to_name}"
        cost = tariffs.resolve_transport_cost(
            leg,
            destination=destination,
            currency=currency,
            check_in_date=check_in_date,
            check_out_date=check_out_date,
            adults=adults,
        )
        if cost is not None:
            items.append(
                {
                    "name": name,
                    "category": "transport",
                    "price": _format_price(float(cost["amount"]), cost["currency"]),
                    "price_currency": cost["currency"],
                    "price_source": cost.get("price_source"),
                    "price_source_name": cost.get("price_source_name"),
                    "price_source_url": cost.get("price_source_url"),
                    "price_reliability": cost.get("price_reliability"),
                    "price_retrieved_at": cost.get("price_retrieved_at"),
                    "note": cost.get("note"),
                }
            )
        else:
            items.append(
                {
                    "name": name,
                    "category": "transport",
                    "price": None,
                    "price_currency": currency,
                    "price_source": "unpriced_transport",
                    "price_source_name": leg.get("source_name"),
                    "price_source_url": leg.get("source_url"),
                    "price_reliability": "unverified",
                    "note": (
                        "Aucun tarif officiel disponible pour ce trajet : "
                        "coût de transport non inventé."
                    ),
                }
            )
    return items


def attach_travel_plan(
    program: dict[str, Any],
    *,
    mode: str | None = None,
    currency: str | None = None,
    route_provider: Callable[[list[dict[str, Any]], str], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Calcule les distances/temps réels et les coûts de transport du programme."""
    if not isinstance(program, dict):
        return {}
    updated = deepcopy(program)
    settings = get_settings()
    selected_mode = routing.normalize_mode(
        mode or updated.get("travel_mode") or settings.default_travel_mode
    )
    selected_currency = normalize_currency(currency or updated.get("currency")) or ""
    destination = str(updated.get("destination") or "")
    provider = route_provider or routing.route_path

    all_legs: list[dict[str, Any]] = []
    for day in updated.get("items") or []:
        if not isinstance(day, dict):
            continue
        stops = day_stops(day)
        legs: list[dict[str, Any]] = []
        if len(stops) >= 2:
            try:
                raw_legs = provider(stops, selected_mode)
            except Exception:  # noqa: BLE001 - repli explicite si le fournisseur échoue
                raw_legs = routing.route_path(stops, selected_mode)
            if isinstance(raw_legs, list):
                legs = [dict(leg) for leg in raw_legs if isinstance(leg, dict)]
                for leg in legs:
                    if not leg.get("mode"):
                        # Le fournisseur a été appelé avec un profil explicite.
                        leg["mode"] = selected_mode
        day["travel_legs"] = legs
        day["travel_distance_km"] = round(
            sum(float(leg.get("distance_km") or 0.0) for leg in legs), 3
        )
        day["travel_duration_minutes"] = round(
            sum(float(leg.get("duration_minutes") or 0.0) for leg in legs), 1
        )
        day_number = int(day.get("day") or 0)
        day["transport_items"] = _transport_items(
            day_number,
            legs,
            destination=destination,
            currency=selected_currency,
            check_in_date=updated.get("check_in_date"),
            check_out_date=updated.get("check_out_date"),
            adults=int(updated.get("adults") or 1),
        )
        all_legs.extend(legs)

    sources: list[dict[str, Any]] = []
    seen_source_urls: set[str] = set()
    for leg in all_legs:
        source_url = leg.get("source_url")
        key = str(source_url or leg.get("source_name") or "")
        if not key or key in seen_source_urls:
            continue
        seen_source_urls.add(key)
        sources.append(
            {
                "name": leg.get("source_name") or "Routage",
                "url": source_url,
                "type": "routing",
            }
        )

    updated["travel_mode"] = selected_mode
    updated["travel_summary"] = {
        "mode": selected_mode,
        "leg_count": len(all_legs),
        "total_distance_km": round(
            sum(float(leg.get("distance_km") or 0.0) for leg in all_legs), 3
        ),
        "total_duration_minutes": round(
            sum(float(leg.get("duration_minutes") or 0.0) for leg in all_legs), 1
        ),
        "real_route_legs": sum(
            1
            for leg in all_legs
            if not leg.get("is_estimate") and leg.get("status") == "ok"
        ),
        "estimated_legs": sum(1 for leg in all_legs if leg.get("is_estimate")),
        "unavailable_legs": sum(
            1 for leg in all_legs if leg.get("status") == "unavailable"
        ),
        "sources": sources,
    }
    return updated


def _allocate_daily_places(
    ordered: list[dict[str, Any]],
    days: int,
) -> list[list[dict[str, Any]]]:
    """Répartit les lieux uniques entre les jours sans répétition (3 max/jour)."""
    allocation: list[list[dict[str, Any]]] = []
    cursor = 0
    total = len(ordered)
    for day_index in range(days):
        remaining_days = days - day_index
        remaining_places = total - cursor
        if remaining_places <= 0:
            allocation.append([])
            continue
        count = max(1, min(3, ceil(remaining_places / remaining_days)))
        allocation.append(ordered[cursor : cursor + count])
        cursor += count
    return allocation


def _slot_for_day(
    items: list[dict[str, Any]],
    day_index: int,
) -> dict[str, Any] | None:
    """Retourne l'élément dédié au jour sans jamais le répéter."""
    return items[day_index] if day_index < len(items) else None


def build_itinerary(
    destination: str,
    days: int,
    *,
    currency: str,
    budget: float | None,
    tourism: Iterable[dict[str, Any]],
    restaurants: Iterable[dict[str, Any]],
    accommodations: Iterable[dict[str, Any]],
    activities: Iterable[dict[str, Any]],
    travel_mode: str | None = None,
    check_in_date: str | None = None,
    check_out_date: str | None = None,
    adults: int = 1,
    route_provider: Callable[[list[dict[str, Any]], str], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Construit un itinéraire limité à trois lieux par jour avec trajets.

    Les lieux touristiques sont ordonnés par proximité puis répartis entre les
    jours sans répétition. Restaurants, hébergements et activités sont triés
    par distance et attribués chacun à un seul jour lorsque le nombre
    d'options le permet.
    """
    duration = max(1, int(days))
    normalized_currency = normalize_currency(currency)
    if normalized_currency is None:
        raise ValueError("Devise absente ou non prise en charge pour l'itinéraire.")
    ordered_tourism = sort_by_distance(list(tourism))
    restaurant_list = sort_by_distance(list(restaurants))
    accommodation_list = sort_by_distance(list(accommodations))
    activity_list = sort_by_distance(list(activities))
    daily_places = _allocate_daily_places(ordered_tourism, duration)

    items: list[dict[str, Any]] = []
    for day_index in range(duration):
        day = day_index + 1
        day_places = daily_places[day_index][:3]
        items.append(
            {
                "day": day,
                "places": day_places,
                "restaurant": _slot_for_day(restaurant_list, day_index),
                "accommodation": _slot_for_day(accommodation_list, day_index),
                "activity": _slot_for_day(activity_list, day_index),
                "opening_notes": [
                    place["opening_hours"]
                    for place in day_places
                    if place.get("opening_hours")
                ],
            }
        )

    now = datetime.now(UTC).isoformat()
    program = {
        "destination": destination,
        "days": duration,
        "currency": normalized_currency,
        "budget": budget,
        "check_in_date": check_in_date,
        "check_out_date": check_out_date,
        "adults": max(1, min(9, int(adults))),
        "created_at": now,
        "updated_at": now,
        "items": items,
        "modification_history": [],
    }
    return attach_travel_plan(
        program,
        mode=travel_mode,
        currency=normalized_currency,
        route_provider=route_provider,
    )
