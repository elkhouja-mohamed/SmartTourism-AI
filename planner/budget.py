"""Ventilation des dépenses du séjour au-dessus du calculateur existant."""

from __future__ import annotations

import unicodedata
from collections import defaultdict, deque
from typing import Any

from tools.budget import calculate_trip_budget

_BREAKDOWN_KEYS = ("lodging", "food", "activities", "transport", "other")

_CATEGORY_ALIASES: dict[str, tuple[str, ...]] = {
    "lodging": (
        "hotel",
        "hebergement",
        "hostel",
        "auberge",
        "riad",
        "camping",
        "guest house",
        "guesthouse",
        "maison d hote",
        "lodge",
        "motel",
        "chalet",
        "accommodation",
        "logement",
    ),
    "food": (
        "restaurant",
        "restauration",
        "cafe",
        "food",
        "cuisine",
        "manger",
        "bistro",
        "brasserie",
        "snack",
        "fast food",
        "bar",
    ),
    "transport": (
        "transport",
        "taxi",
        "bus",
        "train",
        "metro",
        "tram",
        "voiture",
        "car rental",
        "location voiture",
        "carburant",
        "fuel",
        "essence",
        "gasoil",
        "parking",
        "peage",
        "péage",
        "ferry",
        "bateau",
        "navette",
        "shuttle",
        "avion",
        "vol",
        "flight",
        "uber",
        "careem",
    ),
    "activities": (
        "museum",
        "musee",
        "activity",
        "activite",
        "tour",
        "excursion",
        "sport",
        "attraction",
        "tourism",
        "tourisme",
        "place",
        "visite",
        "monument",
        "loisir",
        "leisure",
        "historic",
        "patrimoine",
        "spectacle",
    ),
}


def _normalize_text(value: Any) -> str:
    """Minuscule, sans accents ni séparateurs, pour comparer catégories et noms."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower()
    for char in ("_", "-", "'", "’"):
        text = text.replace(char, " ")
    return " ".join(text.split())


_NORMALIZED_ALIASES: dict[str, tuple[str, ...]] = {
    target: tuple(_normalize_text(alias) for alias in aliases)
    for target, aliases in _CATEGORY_ALIASES.items()
}


def _category(item: dict[str, Any]) -> str:
    """Classe un élément dans une des quatre catégories de dépenses."""
    category = _normalize_text(item.get("category"))
    if category:
        for target, aliases in _NORMALIZED_ALIASES.items():
            if any(alias in category for alias in aliases):
                return target
    name = _normalize_text(item.get("name"))
    if name:
        for target, aliases in _NORMALIZED_ALIASES.items():
            if any(alias in name for alias in aliases):
                return target
    return "other"


def _item_label(item: dict[str, Any], index: int) -> str:
    """Reproduit le libellé utilisé par ``tools.budget`` pour apparier les lignes."""
    name = str(item.get("name") or "").strip()
    category = str(item.get("category") or "").strip()
    if name and category:
        return f"{name} ({category})"
    if name:
        return name
    if category:
        return f"Élément {index} ({category})"
    return f"Élément {index}"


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

    breakdown: dict[str, float] = {key: 0.0 for key in _BREAKDOWN_KEYS}
    unknown: list[str] = []
    missing_by_category: dict[str, int] = {key: 0 for key in _BREAKDOWN_KEYS}

    if report.get("status") == "error":
        report["breakdown"] = breakdown
        report["unknown_expenses"] = unknown
        report["breakdown_missing"] = missing_by_category
        report["daily_estimate"] = None
        return report

    # Associe chaque ligne tarifée à son élément d'origine par son libellé exact
    # (gère les doublons, les parenthèses dans les noms et les prix non exploitables).
    rows_by_label: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
    for row in report.get("known_items") or []:
        if isinstance(row, dict):
            rows_by_label[str(row.get("name") or "")].append(row)

    for index, item in enumerate(items or [], start=1):
        if not isinstance(item, dict):
            continue
        queue = rows_by_label.get(_item_label(item, index))
        if queue:
            row = queue.popleft()
            breakdown[_category(item)] += float(row.get("price") or 0.0)
        else:
            unknown.append(str(item.get("name") or "Élément sans nom"))
            missing_by_category[_category(item)] += 1

    report["breakdown"] = {key: round(value, 2) for key, value in breakdown.items()}
    report["unknown_expenses"] = unknown
    report["breakdown_missing"] = missing_by_category
    report["daily_estimate"] = (
        round(float(report["known_total"] or 0.0) / max(1, int(days)), 2)
        if report.get("known_total") is not None and not unknown
        else None
    )
    report["daily_estimate_status"] = (
        "estimated"
        if report.get("estimated_price_items")
        else "confirmed"
    ) if report.get("daily_estimate") is not None else None
    return report
