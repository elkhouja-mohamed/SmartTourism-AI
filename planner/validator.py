"""Validation programmatique des itinéraires, budgets et prix."""

from __future__ import annotations

from typing import Any

from tools.tariffs import is_safe_public_url

_OFFICIAL_RELIABILITY = {"official", "official_website", "free_mode"}
_TRACEABLE_RELIABILITY = {
    "official",
    "official_website",
    "open_data",
    "declared",
    "cross_checked",
    "free_mode",
}


def _price_traceability(known_items: list[dict[str, Any]]) -> dict[str, Any]:
    priced = [
        item
        for item in known_items
        if isinstance(item, dict) and item.get("price") is not None
    ]
    non_zero = [item for item in priced if float(item.get("price") or 0.0) > 0]
    with_source = [
        item for item in non_zero if is_safe_public_url(item.get("source_url"))
    ]
    official = [
        item
        for item in non_zero
        if item.get("reliability") in _OFFICIAL_RELIABILITY
    ]
    verified = [
        item
        for item in non_zero
        if item.get("verified") is True and item.get("source_url")
    ]
    if not priced:
        level = "none"
    elif not non_zero or (
        len(official) == len(non_zero) and len(verified) == len(non_zero)
    ):
        level = "high"
    elif len(with_source) == len(non_zero):
        level = "medium"
    else:
        level = "low"
    return {
        "total_priced_items": len(priced),
        "priced_items_with_source": len(with_source),
        "official_items": len(official),
        "verified_items": len(verified),
        "unverified_items": max(0, len(non_zero) - len(with_source)),
        "reliability_level": level,
    }


def validate_budget_report(report: dict[str, Any]) -> dict[str, Any]:
    """Vérifie la cohérence, la traçabilité et la fiabilité d'un rapport."""
    errors = list(report.get("errors") or [])
    warnings = list(report.get("notes") or [])

    budget = report.get("budget")
    known_total = report.get("known_total")
    estimated_items = report.get("estimated_price_items") or []
    if report.get("status") == "error":
        valid = False
    elif budget is None:
        valid = True
    elif known_total is None:
        valid = False
        warnings.append("Budget non vérifiable: aucun prix exploitable.")
    elif known_total is not None and known_total > float(budget):
        valid = False
        warnings.append("Le coût connu dépasse le budget défini.")
        if report.get("missing_price_items"):
            warnings.append("Budget non vérifiable: dépenses inconnues présentes.")
    elif report.get("missing_price_items"):
        valid = False
        warnings.append("Budget non vérifiable: dépenses inconnues présentes.")
    elif estimated_items:
        valid = False
        warnings.append(
            "Budget calculé avec des tarifs estimés sourcés, à confirmer auprès "
            "des fournisseurs."
        )
    else:
        valid = True

    known_items = [item for item in (report.get("known_items") or []) if isinstance(item, dict)]
    negative = [
        str(item.get("name") or "Élément")
        for item in known_items
        if item.get("price") is not None and float(item["price"]) < 0
    ]
    if negative:
        valid = False
        errors.append(
            "Prix négatif détecté pour : " + ", ".join(negative[:5])
        )

    breakdown = report.get("breakdown")
    if isinstance(breakdown, dict) and known_total is not None:
        try:
            breakdown_total = round(
                sum(float(value or 0.0) for value in breakdown.values()), 2
            )
            if any(float(value or 0.0) < 0 for value in breakdown.values()):
                valid = False
                errors.append("Ventilation budgétaire négative détectée.")
            if abs(breakdown_total - float(known_total)) > 0.01:
                valid = False
                errors.append(
                    "Incohérence de ventilation : la somme des catégories "
                    f"({breakdown_total:g}) diffère du total connu "
                    f"({float(known_total):g})."
                )
        except (TypeError, ValueError):
            valid = False
            errors.append("Ventilation budgétaire non numérique.")

    unreliable = [
        item
        for item in known_items
        if float(item.get("price") or 0.0) > 0
        and not is_safe_public_url(item.get("source_url"))
    ]
    if unreliable:
        warnings.append(
            f"{len(unreliable)} dépense(s) connue(s) sans lien de source vérifiable."
        )
    weak_reliability = [
        item
        for item in known_items
        if float(item.get("price") or 0.0) > 0
        and item.get("reliability") not in _TRACEABLE_RELIABILITY
    ]
    if weak_reliability:
        warnings.append(
            f"{len(weak_reliability)} dépense(s) sans niveau de fiabilité identifié."
        )

    traceability = _price_traceability(known_items)
    if traceability["reliability_level"] == "low":
        warnings.append(
            "Fiabilité des prix faible : certaines dépenses n'ont pas de source "
            "vérifiable."
        )

    return {
        "valid": valid,
        "errors": errors,
        "warnings": warnings,
        "budget_status": report.get("budget_status"),
        "price_traceability": traceability,
    }
