"""Nœud d'organisation des résultats, de l'itinéraire et du budget.

Transforme les sorties brutes des outils en état structuré :
- liste consolidée des lieux trouvés (avec sources) ;
- programme jour par jour lorsqu'il s'agit d'une planification de séjour ;
- mise à jour ciblée du programme lors d'une demande de modification ;
- calcul/validation du budget à partir des prix explicitement disponibles.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from ai_agent.state import AgentState, Intent
from planner.budget import calculate_planning_budget
from planner.itinerary import build_itinerary
from planner.optimizer import optimize_plan
from planner.validator import validate_budget_report

SEARCH_TOOL_NAMES = {
    "search_tourist_places",
    "search_restaurants",
    "search_accommodations",
    "search_activities",
}

_TARGET_TO_TOOL = {
    "place": "search_tourist_places",
    "restaurant": "search_restaurants",
    "accommodation": "search_accommodations",
    "activity": "search_activities",
}

_TARGET_TO_SLOT = {
    "restaurant": "restaurant",
    "accommodation": "accommodation",
    "activity": "activity",
}


def _tool_places(
    tool_results: list[dict[str, Any]],
    tool_name: str,
) -> list[dict[str, Any]]:
    places: list[dict[str, Any]] = []
    for result in tool_results:
        if result.get("tool") != tool_name:
            continue
        for place in result.get("results") or []:
            if isinstance(place, dict):
                places.append(place)
    return places


def collect_places(tool_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Consolide et déduplique les lieux issus des outils de recherche."""
    places: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for result in tool_results:
        if result.get("tool") not in SEARCH_TOOL_NAMES:
            continue
        for place in result.get("results") or []:
            if not isinstance(place, dict):
                continue
            key = (
                place.get("name"),
                place.get("latitude"),
                place.get("longitude"),
                place.get("source_url"),
            )
            if key in seen:
                continue
            seen.add(key)
            places.append(place)
    return places


def _sources_from_program(program: dict[str, Any]) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for item in program_items(program):
        url = item.get("source_url")
        if not isinstance(url, str) or not url or url in seen_urls:
            continue
        seen_urls.add(url)
        sources.append(
            {
                "name": item.get("source_name")
                or item.get("source")
                or "OpenStreetMap",
                "url": url,
            }
        )
    return sources


def build_program(
    destination: str,
    days: int,
    *,
    currency: str,
    budget: float | None,
    tool_results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Construit un programme cohérent via le moteur spatial modularisé."""
    program = build_itinerary(
        destination,
        days,
        currency=currency,
        budget=budget,
        tourism=_tool_places(tool_results, "search_tourist_places"),
        restaurants=_tool_places(tool_results, "search_restaurants"),
        accommodations=_tool_places(tool_results, "search_accommodations"),
        activities=_tool_places(tool_results, "search_activities"),
    )
    program["sources"] = _sources_from_program(program)
    return program


def program_items(program: dict[str, Any]) -> list[dict[str, Any]]:
    """Aplatit les éléments sélectionnés d'un programme pour le budget."""
    selected: list[dict[str, Any]] = []
    for day in program.get("items") or []:
        if not isinstance(day, dict):
            continue
        for place in day.get("places") or []:
            if isinstance(place, dict):
                selected.append(place)
        for key in ("restaurant", "accommodation", "activity"):
            item = day.get(key)
            if isinstance(item, dict):
                selected.append(item)
    return selected


def _same_item(first: dict[str, Any] | None, second: dict[str, Any]) -> bool:
    if not isinstance(first, dict):
        return False
    if first.get("name") == second.get("name"):
        return True
    first_osm = (first.get("osm_type"), first.get("osm_id"))
    second_osm = (second.get("osm_type"), second.get("osm_id"))
    return bool(
        all(first_osm)
        and all(second_osm)
        and first_osm == second_osm
    )


def _apply_modification(
    program: dict[str, Any],
    modification: dict[str, Any],
    tool_results: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    updated = deepcopy(program)
    action = str(modification.get("action") or "replace")
    target = str(modification.get("target") or "")
    try:
        day_number = int(modification.get("day") or 0)
    except (TypeError, ValueError):
        day_number = 0
    now = datetime.now(UTC).isoformat()
    base_result: dict[str, Any] = {
        "action": action,
        "target": target,
        "day": day_number,
        "success": False,
        "previous": None,
        "new": None,
    }

    day_entry = next(
        (
            item
            for item in updated.get("items") or []
            if isinstance(item, dict) and int(item.get("day") or 0) == day_number
        ),
        None,
    )
    if day_entry is None:
        base_result["reason"] = "day_not_found"
        return updated, base_result

    if target == "place":
        previous_places = list(day_entry.get("places") or [])
        previous = previous_places[0] if previous_places else None
    elif target in _TARGET_TO_SLOT:
        previous = day_entry.get(_TARGET_TO_SLOT[target])
    else:
        base_result["reason"] = "unknown_target"
        return updated, base_result

    base_result["previous"] = previous.get("name") if isinstance(previous, dict) else None

    if action == "remove":
        if target == "place":
            if previous_places:
                day_entry["places"] = previous_places[1:]
                base_result["success"] = True
            else:
                base_result["reason"] = "empty_slot"
        else:
            slot = _TARGET_TO_SLOT[target]
            if day_entry.get(slot) is not None:
                day_entry[slot] = None
                base_result["success"] = True
            else:
                base_result["reason"] = "empty_slot"
    else:
        tool_name = _TARGET_TO_TOOL.get(target)
        candidates = [
            place
            for place in _tool_places(tool_results, tool_name or "")
            if not _same_item(previous, place)
        ]
        # Privilégie une option non déjà utilisée ailleurs dans le programme
        # pour éviter de répéter le même restaurant/hébergement/activité.
        used_items: list[dict[str, Any]] = []
        for item in updated.get("items") or []:
            if not isinstance(item, dict):
                continue
            if int(item.get("day") or 0) == day_number:
                continue
            if target == "place":
                used_items.extend(
                    place
                    for place in item.get("places") or []
                    if isinstance(place, dict)
                )
            elif target in _TARGET_TO_SLOT:
                other = item.get(_TARGET_TO_SLOT[target])
                if isinstance(other, dict):
                    used_items.append(other)
        fresh_candidates = [
            place
            for place in candidates
            if not any(_same_item(place, used) for used in used_items)
        ]
        candidates = fresh_candidates or candidates
        if not candidates:
            base_result["reason"] = "no_replacement_found"
        else:
            replacement = candidates[0]
            base_result["new"] = replacement.get("name")
            base_result["success"] = True
            if target == "place":
                updated_places = list(day_entry.get("places") or [])
                if updated_places:
                    updated_places[0] = replacement
                else:
                    updated_places = [replacement]
                day_entry["places"] = updated_places
            else:
                day_entry[_TARGET_TO_SLOT[target]] = replacement

    if base_result["success"]:
        updated.setdefault("modification_history", []).append(
            {
                "action": action,
                "target": target,
                "day": day_number,
                "previous": base_result["previous"],
                "new": base_result["new"],
                "at": now,
            }
        )
        updated["updated_at"] = now
        updated["sources"] = _sources_from_program(updated)
    return updated, base_result


def _calculate_budget(
    destination: str,
    days: int,
    budget: float | None,
    currency: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    return calculate_planning_budget(
        destination,
        days=days,
        budget=budget,
        currency=currency,
        items=items,
    )


def _find_budget_report(
    tool_results: list[dict[str, Any]],
) -> dict[str, Any] | None:
    for result in reversed(tool_results):
        if result.get("tool") == "calculate_trip_budget":
            return result
    return None


def _replace_budget_result(
    tool_results: list[dict[str, Any]],
    budget_result: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        *[r for r in tool_results if r.get("tool") != "calculate_trip_budget"],
        budget_result,
    ]


def phase_label(report: dict[str, Any] | None) -> str:
    """Résume l'état de validation budgétaire pour le journal des étapes."""
    if not report:
        return "budget indisponible"
    status = report.get("budget_status")
    if status == "within_budget":
        return "budget respecté selon les prix explicites"
    if status == "over_budget":
        return "budget dépassé selon les prix explicites"
    return "budget non vérifiable précisément (prix explicites incomplets)"


def organize_results_node(state: AgentState) -> dict[str, Any]:
    """Organise les résultats, construit/modifie le programme et valide le budget."""
    intent = state.get("intent", Intent.GENERAL)
    if isinstance(intent, str):
        try:
            intent = Intent(intent)
        except ValueError:
            intent = Intent.GENERAL
    entities = state.get("entities") or {}
    if not isinstance(entities, dict):
        entities = {}
    tool_results = list(state.get("tool_results") or [])
    places = collect_places(tool_results)
    modification = state.get("modification")
    existing_program = state.get("program")
    steps: list[str] = []
    updates: dict[str, Any] = {"places": places}

    if isinstance(modification, dict) and isinstance(existing_program, dict):
        updated_program, modification_result = _apply_modification(
            existing_program,
            modification,
            tool_results,
        )
        budget_report = _calculate_budget(
            str(updated_program.get("destination") or ""),
            int(updated_program.get("days") or 1),
            updated_program.get("budget"),
            str(updated_program.get("currency") or "EUR"),
            program_items(updated_program),
        )
        tool_results = _replace_budget_result(tool_results, budget_report)
        updates.update(
            {
                "program": updated_program,
                "modification_result": modification_result,
                "budget_report": budget_report,
                "tool_results": tool_results,
            }
        )
        if modification_result.get("success"):
            steps.append(
                "Programme mis à jour: "
                f"{modification_result.get('target')} du jour "
                f"{modification_result.get('day')} remplacé "
                f"({modification_result.get('previous') or 'aucun'} → "
                f"{modification_result.get('new')})"
            )
        else:
            steps.append(
                "Modification non appliquée: "
                f"{modification_result.get('reason', 'raison inconnue')}"
            )
        steps.append(f"Budget: {phase_label(budget_report)}")
    elif intent == Intent.TRIP_PLANNING and not isinstance(modification, dict):
        destination = str(entities.get("destination") or "").strip()
        if destination:
            try:
                days = max(1, int(entities.get("duration_days") or 3))
            except (TypeError, ValueError):
                days = 3
            currency = str(entities.get("currency") or "EUR")
            budget_value = entities.get("budget")
            budget = float(budget_value) if budget_value is not None else None
            program = build_program(
                destination,
                days,
                currency=currency,
                budget=budget,
                tool_results=tool_results,
            )
            budget_report = _calculate_budget(
                destination,
                days,
                budget,
                currency,
                program_items(program),
            )
            tool_results = _replace_budget_result(tool_results, budget_report)
            updates.update(
                {
                    "program": program,
                    "budget_report": budget_report,
                    "tool_results": tool_results,
                }
            )
            steps.append(
                f"Programme de {days} jour(s) construit pour {destination}"
            )
            steps.append(f"Budget: {phase_label(budget_report)}")
    elif intent == Intent.BUDGET:
        budget_report = _find_budget_report(tool_results)
        if budget_report is not None:
            updates["budget_report"] = budget_report
            steps.append(f"Budget: {phase_label(budget_report)}")

    budget_report = updates.get("budget_report")
    if isinstance(budget_report, dict):
        validation = validate_budget_report(budget_report)
        reference_program = updates.get("program") or existing_program or {}
        alternatives = optimize_plan(reference_program, budget_report)
        updates["budget_validation"] = validation
        updates["budget_alternatives"] = alternatives
        if validation["valid"]:
            steps.append("Validation budgétaire: dépenses cohérentes")
        elif validation["errors"]:
            steps.append("Validation budgétaire: données invalides")
        else:
            steps.append("Validation budgétaire: dépenses inconnues ou budget dépassé")
        if alternatives["needed"]:
            steps.append(
                f"Optimisation: {len(alternatives['alternatives'])} alternative(s) proposée(s)"
            )

    if not steps:
        steps.append("Résultats des outils organisés")
    updates["steps"] = steps
    return updates
