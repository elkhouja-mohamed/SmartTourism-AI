"""Validation programmatique des itinéraires et budgets."""

from __future__ import annotations

from typing import Any


def validate_budget_report(report: dict[str, Any]) -> dict[str, Any]:
    """Vérifie la cohérence d'un rapport sans dépendre du modèle IA."""
    errors = list(report.get("errors") or [])
    warnings = list(report.get("notes") or [])

    budget = report.get("budget")
    known_total = report.get("known_total")
    if report.get("status") == "error":
        valid = False
    elif budget is None:
        valid = True
    elif known_total is None:
        valid = False
        warnings.append("Budget non vérifiable: aucun prix exploitable.")
    elif report.get("missing_price_items"):
        valid = False
        warnings.append("Budget non vérifiable: dépenses inconnues présentes.")
    elif known_total > float(budget):
        valid = False
        warnings.append("Le coût connu dépasse le budget défini.")
    else:
        valid = True

    known_items = report.get("known_items") or []
    unreliable = [
        item for item in known_items
        if not item.get("source_url")
    ]
    if unreliable:
        warnings.append(
            f"{len(unreliable)} dépense(s) connue(s) sans lien de source vérifiable."
        )

    return {
        "valid": valid,
        "errors": errors,
        "warnings": warnings,
        "budget_status": report.get("budget_status"),
    }
