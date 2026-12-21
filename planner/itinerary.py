"""Construction d'itinéraires journaliers avec organisation spatiale."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from math import asin, cos, radians, sin, sqrt
from typing import Any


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
) -> dict[str, Any]:
    """Construit un itinéraire limité à trois lieux par jour."""
    duration = max(1, int(days))
    ordered_tourism = sort_by_distance(list(tourism))
    restaurant_list = list(restaurants)
    accommodation_list = list(accommodations)
    activity_list = sort_by_distance(list(activities))

    items: list[dict[str, Any]] = []
    for day in range(1, duration + 1):
        day_places = ordered_tourism[
            (day - 1) * 3 : min(day * 3, len(ordered_tourism))
        ]
        if not day_places:
            start = (day - 1) % max(1, len(ordered_tourism)) if ordered_tourism else 0
            day_places = ordered_tourism[start:start + 3]
        items.append(
            {
                "day": day,
                "places": day_places[:3],
                "restaurant": restaurant_list[(day - 1) % len(restaurant_list)] if restaurant_list else None,
                "accommodation": accommodation_list[(day - 1) % len(accommodation_list)] if accommodation_list else None,
                "activity": activity_list[(day - 1) % len(activity_list)] if activity_list else None,
                "opening_notes": [
                    place["opening_hours"]
                    for place in day_places
                    if place.get("opening_hours")
                ],
            }
        )

    now = datetime.now(UTC).isoformat()
    return {
        "destination": destination,
        "days": duration,
        "currency": currency,
        "budget": budget,
        "created_at": now,
        "updated_at": now,
        "items": items,
        "modification_history": [],
    }
