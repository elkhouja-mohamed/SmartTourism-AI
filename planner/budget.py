"""Ventilation des dépenses du séjour au-dessus du calculateur existant."""

from __future__ import annotations

import unicodedata
from collections import defaultdict, deque
from math import ceil
from typing import Any

from tools.budget import calculate_trip_budget
from tools.exchange_rates import convert_to_mad

_BREAKDOWN_KEYS = ("lodging", "food", "activities", "transport", "other")
_PEDAGOGICAL_RATES_MAD = {
    "lodging": 500.0,
    "food": 80.0,
    "activities": 100.0,
    "transport": 25.0,
    "other": 50.0,
}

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
    adults: int = 1,
    budget: float | None,
    currency: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Ajoute ventilation et hypothèses pédagogiques au calcul strict."""
    report = calculate_trip_budget(
        destination,
        days=days,
        budget=budget,
        currency=currency,
        items=items,
    ).as_dict()

    breakdown: dict[str, float] = {key: 0.0 for key in _BREAKDOWN_KEYS}
    pedagogical_breakdown: dict[str, float] = {key: 0.0 for key in _BREAKDOWN_KEYS}
    unknown: list[str] = []
    missing_by_category: dict[str, int] = {key: 0 for key in _BREAKDOWN_KEYS}
    known_by_category: dict[str, int] = {key: 0 for key in _BREAKDOWN_KEYS}

    if report.get("status") == "error":
        report["breakdown"] = breakdown
        report["pedagogical_breakdown"] = pedagogical_breakdown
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
            category = _category(item)
            breakdown[category] += float(row.get("price") or 0.0)
            known_by_category[category] += 1
        else:
            category = _category(item)
            label = str(item.get("name") or "Élément sans nom")
            unknown.append(label)
            missing_by_category[category] += 1

    report["breakdown"] = {key: round(value, 2) for key, value in breakdown.items()}
    report["pedagogical_breakdown"] = pedagogical_breakdown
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

    estimate_counts = {
        category: missing_by_category[category]
        for category in _PEDAGOGICAL_RATES_MAD
        if missing_by_category[category]
    }
    food_slots = max(
        estimate_counts.get("food", 0),
        max(0, int(days) - known_by_category["food"]),
    )
    if food_slots:
        estimate_counts["food"] = food_slots
    if (
        not known_by_category["lodging"]
        and not estimate_counts.get("lodging")
        and int(days) > 1
    ):
        estimate_counts["lodging"] = 1
    estimate_counts["transport"] = max(
        estimate_counts.get("transport", 0),
        max(1, int(days)),
    )
    estimate_counts["other"] = max(
        estimate_counts.get("other", 0),
        max(1, int(days)),
    )

    if estimate_counts:
        traveler_count = max(1, min(9, int(adults or 1)))
        rate_to_currency = 1.0
        exchange = None
        can_convert = currency == "MAD"
        if not can_convert:
            exchange = convert_to_mad(1.0, currency)
            if exchange is not None and float(exchange.get("amount") or 0.0) > 0:
                rate_to_currency = 1.0 / float(exchange["amount"])
                can_convert = True

        covered_items = 0
        estimate_quantities: dict[str, int] = {}
        if can_convert:
            for category, count in estimate_counts.items():
                if category == "lodging":
                    nights = max(0, int(days) - 1)
                    if not nights:
                        continue
                    quantity = ceil(traveler_count / 2) * nights
                elif category in {"transport", "other"}:
                    quantity = count * traveler_count
                else:
                    quantity = count * traveler_count
                if category in {"transport", "other"}:
                    expected_amount = (
                        _PEDAGOGICAL_RATES_MAD[category]
                        * quantity
                        * rate_to_currency
                    )
                    pedagogical_breakdown[category] = max(
                        0.0,
                        expected_amount - breakdown[category],
                    )
                    estimate_quantities[category] = quantity
                    covered_items += missing_by_category[category]
                    continue
                estimate_quantities[category] = quantity
                pedagogical_breakdown[category] = (
                    _PEDAGOGICAL_RATES_MAD[category]
                    * quantity
                    * rate_to_currency
                )
                covered_items += missing_by_category[category]

        assumed_total = round(sum(pedagogical_breakdown.values()), 2)
        known_total = float(report.get("known_total") or 0.0)
        estimate_complete = can_convert and covered_items == len(unknown)
        report["pedagogical_breakdown"] = {
            key: round(value, 2)
            for key, value in pedagogical_breakdown.items()
        }
        if can_convert:
            report["pedagogical_estimate"] = {
                "currency": currency,
                "total": round(known_total + assumed_total, 2),
                "known_total": round(known_total, 2),
                "assumed_total": assumed_total,
                "complete": estimate_complete,
                "remaining": (
                    round(float(budget) - known_total - assumed_total, 2)
                    if budget is not None
                    else None
                ),
                "items": [
                    {
                        "category": category,
                        "unit_rate_mad": _PEDAGOGICAL_RATES_MAD[category],
                        "quantity": estimate_quantities[category],
                        "amount": round(value, 2),
                        "currency": currency,
                    }
                    for category, value in pedagogical_breakdown.items()
                    if value > 0 and category in estimate_quantities
                ],
                "assumptions": [
                    "Hébergement : 500 MAD par chambre et par nuit, deux voyageurs par chambre; nuits = jours - 1.",
                    "Restauration : 80 MAD par voyageur et par jour (un repas); les repas déjà tarifés sont déduits.",
                    "Activités : 100 MAD par voyageur et par visite/activité planifiée.",
                    "Transport : enveloppe de 25 MAD par voyageur et par jour; les coûts déjà tarifés sont déduits.",
                    "Autres dépenses : enveloppe de 50 MAD par voyageur et par jour; les coûts déjà tarifés sont déduits.",
                ],
                "note": (
                    "Hypothèses pédagogiques non sourcées, à remplacer par les tarifs réels."
                ),
                "exchange_source": (
                    exchange.get("source_name")
                    if exchange and currency != "MAD"
                    else None
                ),
                "exchange_source_url": (
                    exchange.get("source_url")
                    if exchange and currency != "MAD"
                    else None
                ),
            }
        else:
            report["pedagogical_estimate"] = None
            message = (
                f"Estimation pédagogique indisponible : taux de conversion "
                f"vers {currency} indisponible."
            )
            report["pedagogical_estimate_error"] = message
            report.setdefault("notes", []).append(message)
    return report
