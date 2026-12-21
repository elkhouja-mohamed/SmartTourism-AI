"""Ventilation des dépenses du séjour au-dessus du calculateur existant."""

from __future__ import annotations

from typing import Any

from tools.budget import calculate_trip_budget

_CATEGORY_ALIASES = {
    "lodging": ("hotel", "hébergement", "hostel", "riad", "camping", "guest house"),
    "food": ("restaurant", "cafe", "food", "cuisine", "manger"),
    "activities": ("museum", "activity", "tour", "excursion", "sport", "attraction", "tourism", "place"),
}


def _category(item: dict[str, Any]) -> str:
    category = str(item.get("category") or "other").lower()
    name = str(item.get("name") or "").lower()
    for target, aliases in _CATEGORY_ALIASES.items():
        if any(alias in category or alias in name for alias in aliases):
            return target
    return "other"


def calculate_planning_budget(
    destination: str,
    *,
    days: int,
    budget: float | None,
    currency: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Ajoute la ventilation par catégorie au résultat strict du moteur existant."""
    report = calculate_trip_budget(
        destination,
        days=days,
        budget=budget,
        currency=currency,
        items=items,
    ).as_dict()

    breakdown: dict[str, float] = {"lodging": 0.0, "food": 0.0, "activities": 0.0, "other": 0.0}
    unknown: list[str] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "Élément sans nom")
        price = item.get("price")
        if price is None:
            unknown.append(name)
            continue

    for row in report.get("known_items") or []:
        original_name = str(row.get("name") or "").split(" (", 1)[0]
        matched = next((item for item in items if item.get("name") == original_name), {})
        breakdown[_category(matched)] += float(row.get("price") or 0.0)

    report["breakdown"] = {key: round(value, 2) for key, value in breakdown.items()}
    report["unknown_expenses"] = unknown
    report["daily_estimate"] = (
        round(float(report["known_total"] or 0.0) / max(1, int(days)), 2)
        if report.get("known_total") is not None
        else None
    )
    return report
