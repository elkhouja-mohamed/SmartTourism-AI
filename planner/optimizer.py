"""Optimisation déterministe des itinéraires lorsque le budget est dépassé.

L'optimiseur propose toujours des alternatives explicables. Lorsque le budget
est renseigné et que les coûts connus dépassent ce budget, il applique aussi
des remplacements mesurables (activités/visites/restaurants/hébergements moins
chers ou gratuits issus des résultats réellement trouvés) sans jamais inventer
de prix. Les changements et l'économie estimée sont tracés.
"""

from __future__ import annotations

import re
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from planner.budget import _category
from planner.itinerary import attach_travel_plan
from tools.budget import normalize_currency, parse_price, price_quantity

_FREE_MARKERS = ("gratuit", "free", "libre", "public", "park", "garden", "jardin")

_SLOT_KEYS = {
    "restaurant": ("restaurant",),
    "accommodation": ("accommodation",),
    "activity": ("activity",),
    "place": ("places",),
}


def _price(item: dict[str, Any]) -> tuple[float | None, bool]:
    """Analyse souple utilisée pour décider des alternatives à proposer."""
    price = item.get("price")
    if price is None:
        return None, False
    text = str(price).lower()
    if any(marker in text for marker in _FREE_MARKERS):
        return 0.0, True
    match = re.match(r"(\d+(?:[.,]\d+)?)", text)
    return (float(match.group(1).replace(",", ".")), True) if match else (None, False)


def _item_cost(item: dict[str, Any], currency: str) -> float | None:
    if not isinstance(item, dict):
        return None
    amount, _detected, convertible = parse_price(
        item.get("price"),
        item_currency=item.get("price_currency"),
        target_currency=currency,
    )
    if amount is None or not convertible or amount < 0:
        return None
    return round(float(amount) * price_quantity(item), 2)


def _program_budget_items(program: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for day in program.get("items") or []:
        if not isinstance(day, dict):
            continue
        for place in day.get("places") or []:
            if isinstance(place, dict):
                items.append(place)
        for key in ("restaurant", "accommodation", "activity"):
            item = day.get(key)
            if isinstance(item, dict):
                items.append(item)
        for item in day.get("transport_items") or []:
            if isinstance(item, dict):
                items.append(item)
    return items


def _known_cost(program: dict[str, Any], currency: str) -> float:
    total = 0.0
    for item in _program_budget_items(program):
        cost = _item_cost(item, currency)
        if cost is not None:
            total += cost
    return round(total, 2)


def _same_item(first: dict[str, Any] | None, second: dict[str, Any]) -> bool:
    if not isinstance(first, dict):
        return False
    if first.get("name") and first.get("name") == second.get("name"):
        return True
    first_latitude = first.get("latitude")
    first_longitude = first.get("longitude")
    return bool(
        first_latitude is not None
        and first_longitude is not None
        and first_latitude == second.get("latitude")
        and first_longitude == second.get("longitude")
    )


def _used_items(program: dict[str, Any]) -> list[dict[str, Any]]:
    used: list[dict[str, Any]] = []
    for day in program.get("items") or []:
        if not isinstance(day, dict):
            continue
        for place in day.get("places") or []:
            if isinstance(place, dict):
                used.append(place)
        for key in ("restaurant", "accommodation", "activity"):
            if isinstance(day.get(key), dict):
                used.append(day[key])
    return used


def _prepare_candidates(
    candidates: dict[str, list[dict[str, Any]]] | list[dict[str, Any]] | None,
) -> dict[str, list[dict[str, Any]]]:
    prepared: dict[str, list[dict[str, Any]]] = {
        "place": [],
        "restaurant": [],
        "accommodation": [],
        "activity": [],
    }
    if not candidates:
        return prepared
    if isinstance(candidates, dict):
        for kind, values in candidates.items():
            if kind not in prepared or not isinstance(values, list):
                continue
            prepared[kind].extend(
                copy for copy in values if isinstance(copy, dict)
            )
        return prepared
    if isinstance(candidates, list):
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            category = _category(candidate)
            if category == "restaurant":
                prepared["restaurant"].append(candidate)
            elif category == "lodging":
                prepared["accommodation"].append(candidate)
            else:
                prepared["place"].append(candidate)
    return prepared


def _cheapest_replacement(
    candidates: list[dict[str, Any]],
    *,
    current: dict[str, Any] | None,
    current_cost: float | None,
    used: list[dict[str, Any]],
    currency: str,
) -> tuple[dict[str, Any], float] | None:
    best: tuple[dict[str, Any], float] | None = None
    for candidate in candidates:
        if _same_item(current, candidate):
            continue
        if any(_same_item(candidate, item) for item in used):
            continue
        cost = _item_cost(candidate, currency)
        if cost is None:
            continue
        if current_cost is not None and cost >= current_cost:
            continue
        if best is None or cost < best[1]:
            best = (candidate, cost)
    return best


def _record_change(
    changes: list[dict[str, Any]],
    *,
    day: int,
    slot: str,
    action: str,
    previous: dict[str, Any] | None,
    new: dict[str, Any] | None,
    saving: float,
) -> None:
    changes.append(
        {
            "day": day,
            "slot": slot,
            "action": action,
            "previous": previous.get("name") if isinstance(previous, dict) else None,
            "new": new.get("name") if isinstance(new, dict) else None,
            "saving": round(max(0.0, float(saving)), 2),
        }
    )


def _optimize_program(
    program: dict[str, Any],
    *,
    budget: float,
    currency: str,
    candidates: dict[str, list[dict[str, Any]]],
) -> tuple[dict[str, Any], list[dict[str, Any]], float, float]:
    optimized = deepcopy(program)
    changes: list[dict[str, Any]] = []
    before_total = _known_cost(optimized, currency)
    current_total = before_total
    if current_total <= budget:
        return optimized, changes, before_total, current_total

    def still_over() -> bool:
        return current_total > budget

    # 1. Remplacer les activités payantes par des activités gratuites/moins chères.
    for day in optimized.get("items") or []:
        if not still_over() or not isinstance(day, dict):
            continue
        activity = day.get("activity")
        if not isinstance(activity, dict):
            continue
        cost = _item_cost(activity, currency)
        if not cost:
            continue
        replacement = _cheapest_replacement(
            candidates["activity"],
            current=activity,
            current_cost=cost,
            used=_used_items(optimized),
            currency=currency,
        )
        if replacement is not None:
            day["activity"] = replacement[0]
            saving = cost - replacement[1]
            current_total = round(current_total - saving, 2)
            _record_change(
                changes,
                day=int(day.get("day") or 0),
                slot="activity",
                action="replace",
                previous=activity,
                new=replacement[0],
                saving=saving,
            )
        elif still_over():
            day["activity"] = None
            current_total = round(current_total - cost, 2)
            _record_change(
                changes,
                day=int(day.get("day") or 0),
                slot="activity",
                action="remove",
                previous=activity,
                new=None,
                saving=cost,
            )

    # 2. Remplacer les restaurants coûteux par des options moins chères.
    restaurant_days = []
    for day in optimized.get("items") or []:
        if not isinstance(day, dict):
            continue
        restaurant = day.get("restaurant")
        if isinstance(restaurant, dict):
            cost = _item_cost(restaurant, currency)
            if cost and cost > 0:
                restaurant_days.append((cost, day))
    for cost, day in sorted(restaurant_days, key=lambda pair: pair[0], reverse=True):
        if not still_over():
            break
        restaurant = day.get("restaurant")
        replacement = _cheapest_replacement(
            candidates["restaurant"],
            current=restaurant,
            current_cost=cost,
            used=_used_items(optimized),
            currency=currency,
        )
        if replacement is not None:
            day["restaurant"] = replacement[0]
            saving = cost - replacement[1]
            current_total = round(current_total - saving, 2)
            _record_change(
                changes,
                day=int(day.get("day") or 0),
                slot="restaurant",
                action="replace",
                previous=restaurant,
                new=replacement[0],
                saving=saving,
            )

    # 3. Remplacer ou retirer les visites payantes supplémentaires.
    for day in optimized.get("items") or []:
        if not still_over() or not isinstance(day, dict):
            continue
        places = list(day.get("places") or [])
        index = 0
        while index < len(places) and still_over():
            place = places[index]
            if not isinstance(place, dict):
                index += 1
                continue
            cost = _item_cost(place, currency)
            if not cost:
                index += 1
                continue
            replacement = _cheapest_replacement(
                candidates["place"],
                current=place,
                current_cost=cost,
                used=_used_items(optimized),
                currency=currency,
            )
            if replacement is not None:
                places[index] = replacement[0]
                day["places"] = places
                saving = cost - replacement[1]
                current_total = round(current_total - saving, 2)
                _record_change(
                    changes,
                    day=int(day.get("day") or 0),
                    slot="place",
                    action="replace",
                    previous=place,
                    new=replacement[0],
                    saving=saving,
                )
                index += 1
                continue
            if len(places) > 1 and still_over():
                places.pop(index)
                day["places"] = places
                current_total = round(current_total - cost, 2)
                _record_change(
                    changes,
                    day=int(day.get("day") or 0),
                    slot="place",
                    action="remove",
                    previous=place,
                    new=None,
                    saving=cost,
                )
                continue
            index += 1
        day["places"] = places

    # 4. Choisir un hébergement moins cher lorsqu'une option fiable existe.
    accommodation_days = []
    for day in optimized.get("items") or []:
        if not isinstance(day, dict):
            continue
        accommodation = day.get("accommodation")
        if isinstance(accommodation, dict):
            cost = _item_cost(accommodation, currency)
            if cost and cost > 0:
                accommodation_days.append((cost, day))
    for cost, day in sorted(accommodation_days, key=lambda pair: pair[0], reverse=True):
        if not still_over():
            break
        accommodation = day.get("accommodation")
        replacement = _cheapest_replacement(
            candidates["accommodation"],
            current=accommodation,
            current_cost=cost,
            used=_used_items(optimized),
            currency=currency,
        )
        if replacement is not None:
            day["accommodation"] = replacement[0]
            saving = cost - replacement[1]
            current_total = round(current_total - saving, 2)
            _record_change(
                changes,
                day=int(day.get("day") or 0),
                slot="accommodation",
                action="replace",
                previous=accommodation,
                new=replacement[0],
                saving=saving,
            )

    # 5. En dernier recours, retirer les restaurants encore trop coûteux.
    if still_over():
        remaining = []
        for day in optimized.get("items") or []:
            if not isinstance(day, dict):
                continue
            restaurant = day.get("restaurant")
            if isinstance(restaurant, dict):
                cost = _item_cost(restaurant, currency)
                if cost and cost > 0:
                    remaining.append((cost, day))
        for cost, day in sorted(remaining, key=lambda pair: pair[0], reverse=True):
            if not still_over():
                break
            restaurant = day.get("restaurant")
            day["restaurant"] = None
            current_total = round(current_total - cost, 2)
            _record_change(
                changes,
                day=int(day.get("day") or 0),
                slot="restaurant",
                action="remove",
                previous=restaurant,
                new=None,
                saving=cost,
            )

    if changes:
        now = datetime.now(UTC).isoformat()
        optimized["updated_at"] = now
        optimized = attach_travel_plan(
            optimized,
            mode=optimized.get("travel_mode"),
            currency=currency,
        )
        # Le recalcul des trajets peut modifier les coûts de transport :
        # on réévalue le total après application des changements.
        current_total = _known_cost(optimized, currency)
        optimized.setdefault("optimization_history", []).append(
            {
                "at": now,
                "trigger": "budget_exceeded",
                "budget": budget,
                "currency": currency,
                "before_total": before_total,
                "after_total": current_total,
                "changes": changes,
            }
        )
    return optimized, changes, before_total, current_total


def optimize_plan(
    program: dict[str, Any],
    report: dict[str, Any],
    *,
    candidates: dict[str, list[dict[str, Any]]] | list[dict[str, Any]] | None = None,
    apply_changes: bool = True,
) -> dict[str, Any]:
    """Propose des alternatives et optimise automatiquement si nécessaire."""
    alternatives: list[dict[str, Any]] = []
    budget_status = report.get("budget_status")
    indicative_status = report.get("indicative_status")

    budget = report.get("budget")
    known_total = report.get("known_total")
    known_over_budget = False
    if budget is not None and known_total is not None:
        try:
            known_over_budget = float(known_total) > float(budget)
        except (TypeError, ValueError):
            known_over_budget = False

    if (
        budget_status != "over_budget"
        and indicative_status != "over_budget"
        and not known_over_budget
    ):
        return {
            "needed": False,
            "alternatives": alternatives,
            "applied": False,
            "changes": [],
            "optimized_program": None,
        }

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

    currency = normalize_currency(report.get("currency") or program.get("currency")) or ""
    result: dict[str, Any] = {
        "needed": True,
        "alternatives": alternatives,
        "applied": False,
        "changes": [],
        "optimized_program": None,
        "budget": budget,
        "currency": currency,
    }
    if budget is None or not apply_changes:
        return result
    if not currency:
        result["error"] = (
            "Devise absente ou non prise en charge : optimisation chiffrée impossible."
        )
        return result

    prepared = _prepare_candidates(candidates)
    optimized, changes, before_total, after_total = _optimize_program(
        program,
        budget=float(budget),
        currency=currency,
        candidates=prepared,
    )
    result.update(
        {
            "applied": bool(changes),
            "changes": changes,
            "before_total": before_total,
            "after_total": after_total,
            "estimated_savings": round(max(0.0, before_total - after_total), 2),
            "optimized_program": optimized if changes else None,
        }
    )
    return result
