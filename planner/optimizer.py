"""Optimisation déterministe des propositions trop coûteuses."""

from __future__ import annotations

from typing import Any

_FREE_MARKERS = ("gratuit", "free", "libre", "public", "park", "garden", "jardin")


def _price(item: dict[str, Any]) -> tuple[float | None, bool]:
    price = item.get("price")
    if price is None:
        return None, False
    text = str(price).lower()
    if any(marker in text for marker in _FREE_MARKERS):
        return 0.0, True
    import re
    match = re.match(r"(\d+(?:[.,]\d+)?)", text)
    return (float(match.group(1).replace(",", ".")), True) if match else (None, False)


def optimize_plan(
    program: dict[str, Any],
    report: dict[str, Any],
) -> dict[str, Any]:
    """Propose des alternatives lorsque le budget est dépassé ou non vérifié."""
    alternatives: list[dict[str, Any]] = []
    budget_status = report.get("budget_status")
    indicative_status = report.get("indicative_status")

    if budget_status != "over_budget" and indicative_status != "over_budget":
        return {"needed": False, "alternatives": alternatives}

    alternatives.append({
        "action": "free_activities",
        "description": "Privilégier les jardins, parcs et attractions gratuites.",
    })
    alternatives.append({
        "action": "reduce_activity_count",
        "description": "Réduire à une activité payante maximum par jour.",
    })

    for day in program.get("items") or []:
        if not isinstance(day, dict):
            continue
        restaurant = day.get("restaurant")
        if isinstance(restaurant, dict):
            amount, parsed = _price(restaurant)
            if not parsed or (amount is not None and amount > 150):
                alternatives.append({
                    "action": "replace_restaurant",
                    "day": day.get("day"),
                    "description": "Choisir un restaurant économique ou une adresse sans réservation coûteuse.",
                })

    alternatives.append({
        "action": "budget_accommodation",
        "description": "Comparer les hébergements les moins chers ayant une source vérifiable.",
    })
    return {"needed": True, "alternatives": alternatives}
