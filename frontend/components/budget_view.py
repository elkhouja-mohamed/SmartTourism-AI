"""Composants réutilisables d'affichage budgétaire."""

from __future__ import annotations

from typing import Any

import streamlit as st

BREAKDOWN_LABELS = {
    "lodging": ("Hébergement", "#0f766e"),
    "food": ("Restauration", "#ea580c"),
    "activities": ("Activités & visites", "#2563eb"),
    "transport": ("Transport", "#0891b2"),
    "other": ("Autres dépenses", "#7c3aed"),
}


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _format_amount(value: float, currency: str) -> str:
    if value.is_integer():
        return f"{value:,.0f} {currency}".replace(",", " ")
    return f"{value:,.2f} {currency}".replace(",", " ")


def _percentage_shares(values: dict[str, float], total: float) -> dict[str, int]:
    """Répartit 100 % entre les catégories (méthode du plus fort reste)."""
    if total <= 0:
        return {key: 0 for key in values}
    raw = {key: max(0.0, value) / total * 100 for key, value in values.items()}
    shares = {key: int(raw[key]) for key in raw}
    missing = 100 - sum(shares.values())
    ranked = sorted(
        raw,
        key=lambda key: (raw[key] - shares[key], values[key]),
        reverse=True,
    )
    for key in ranked[: max(0, missing)]:
        shares[key] += 1
    return shares


def render_budget_summary(
    report: dict[str, Any] | None,
    *,
    fallback_currency: str = "MAD",
    show_breakdown: bool = True,
    detail_key: str = "budget_detail",
) -> None:
    """Affiche le coût, le budget restant et la ventilation par catégorie."""
    if not isinstance(report, dict) or not report:
        st.info(
            "Aucun rapport budgétaire disponible. Lancez une planification "
            "pour obtenir une estimation détaillée."
        )
        return

    if report.get("status") == "error":
        errors = report.get("errors") or ["Calcul budgétaire impossible."]
        st.error(" ".join(str(error) for error in errors))
        return

    currency = str(report.get("currency") or fallback_currency)
    known_total = _number(report.get("known_total"))
    estimated_total = _number(report.get("estimated_total"))
    estimated_items = report.get("estimated_price_items") or []
    estimate = report.get("indicative_estimate") or {}
    estimate_total = (
        _number(estimate.get("total"))
        if isinstance(estimate, dict) and estimate.get("total") is not None
        else estimated_total if estimated_items else None
    )
    budget = _number(report.get("budget"))
    breakdown = report.get("breakdown") or {}
    unknown = report.get("unknown_expenses") or report.get("missing_price_items") or []
    daily = _number(report.get("daily_estimate"))

    reference_total = known_total if known_total is not None else estimate_total
    remaining = (
        budget - reference_total
        if budget is not None and reference_total is not None and not unknown
        else None
    )

    col_total, col_estimate, col_budget, col_remaining = st.columns(4)
    col_total.metric(
        "Total des coûts connus",
        _format_amount(known_total, currency) if known_total is not None else "—",
    )
    col_estimate.metric(
        "Dont estimations sourcées",
        _format_amount(estimate_total, currency) if estimate_total is not None else "Aucune",
    )
    col_budget.metric(
        "Budget défini",
        _format_amount(budget, currency) if budget is not None else "Non précisé",
    )
    col_remaining.metric(
        "Budget restant",
        (
            _format_amount(remaining, currency)
            + (" (estimé)" if report.get("remaining_status") == "estimated" else "")
            if remaining is not None
            else "Indisponible"
        ),
        delta=(
            f"{remaining:+,.0f} {currency}".replace(",", " ")
            if remaining is not None
            else None
        ),
        delta_color="normal" if (remaining or 0) >= 0 else "inverse",
    )

    status = report.get("budget_status")
    indicative_status = report.get("indicative_status")
    if status == "over_budget":
        st.error(
            f"Le budget de {_format_amount(budget, currency)} est dépassé "
            "selon les prix explicites disponibles."
        )
    elif status == "within_budget":
        st.success(
            f"Le budget de {_format_amount(budget, currency)} est respecté "
            "selon les prix explicites disponibles."
        )
    elif budget is not None and indicative_status == "over_budget":
        st.warning(
            f"Le budget de {_format_amount(budget, currency)} est inférieur à "
            "l'estimation indicative : privilégiez des options économiques ou "
            "réduisez la durée."
        )
    elif budget is not None and indicative_status == "within_budget":
        st.info(
            f"Le budget de {_format_amount(budget, currency)} couvre "
            "l'estimation indicative. Certains prix restent à confirmer."
        )
    elif budget is not None and (unknown or known_total is None):
        st.warning(
            "Le budget ne peut pas être confirmé : certains tarifs sont "
            "indisponibles. Le solde restant n'est donc pas calculé."
        )

    if budget is not None and reference_total is not None and not unknown and budget > 0:
        ratio = max(0.0, min(1.0, reference_total / budget))
        st.progress(
            ratio,
            text=(
                f"Utilisation du budget : {ratio:.0%} "
                f"({_format_amount(reference_total, currency)} / "
                f"{_format_amount(budget, currency)})"
            ),
        )

    if show_breakdown and isinstance(breakdown, dict) and breakdown:
        st.markdown("#### Dépenses par catégorie")
        values = {
            category: max(0.0, _number(breakdown.get(category)) or 0.0)
            for category in BREAKDOWN_LABELS
        }
        total_breakdown = sum(values.values())
        shares = _percentage_shares(values, total_breakdown)
        missing_by_category = report.get("breakdown_missing") or {}
        if total_breakdown <= 0:
            st.caption(
            "Aucun coût n'a pu être additionné par catégorie ; les lignes "
            "sans prix sont indiquées comme indisponibles."
            )
        for category, (label, color) in BREAKDOWN_LABELS.items():
            value = values[category]
            share_pct = shares[category]
            display_value = (
                "Indisponible"
                if (
                    value == 0
                    and (
                        int(missing_by_category.get(category) or 0) > 0
                        or (unknown and not missing_by_category)
                    )
                )
                else _format_amount(value, currency)
            )
            st.markdown(
                f"""
                <div style="margin-bottom:0.55rem">
                  <div style="display:flex;justify-content:space-between;
                              font-size:0.9rem;color:#0f3d3e">
                    <span style="display:inline-flex;align-items:center;gap:0.4rem">
                      <span style="display:inline-block;width:0.55rem;height:0.55rem;
                                   border-radius:50%;background:{color}"></span>
                      {label}
                    </span>
                    <span>{display_value} · {share_pct}% des prix trouvés</span>
                  </div>
                  <div style="height:8px;background:#e2e8f0;border-radius:999px;
                              overflow:hidden;margin-top:3px">
                    <div style="height:100%;width:{share_pct}%;
                                background:{color};border-radius:999px"></div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    details: list[str] = []
    confirmed_total = _number(report.get("confirmed_total"))
    if confirmed_total is not None:
        details.append(
            f"Part confirmée par une source officielle : "
            f"{_format_amount(confirmed_total, currency)}"
        )
    if daily is not None:
        details.append(
            f"Coût moyen par jour (coûts sourcés) : "
            f"{_format_amount(daily, currency)}"
            + (
                " (estimé)"
                if report.get("daily_estimate_status") == "estimated"
                else ""
            )
        )
    if unknown:
        details.append(
            f"{len(unknown)} élément(s) sans prix explicite dans la source."
        )
    if details:
        st.caption(" · ".join(details))

    if not show_breakdown:
        return

    with st.expander("Détail du rapport budgétaire", key=detail_key):
        known_items = report.get("known_items") or []
        if known_items:
            st.markdown("**Prix explicitement trouvés**")
            for item in known_items:
                name = item.get("name") or "Élément"
                price = _number(item.get("price"))
                if price is None:
                    continue
                source = item.get("source_url")
                source_name = str(item.get("source_name") or "source")
                quantity = _number(item.get("quantity"))
                unit_price = _number(item.get("unit_price"))
                line = f"- {name} : {_format_amount(price, currency)}"
                if (
                    quantity is not None
                    and quantity > 1
                    and unit_price is not None
                ):
                    line += (
                        f" ({quantity:g} × "
                        f"{_format_amount(unit_price, currency)})"
                    )
                elif item.get("price_unit") == "per_night":
                    line += " (prix indiqué par nuit)"
                reliability = item.get("reliability")
                retrieved_at = item.get("retrieved_at")
                status = item.get("status")
                if status == "confirmed":
                    line += " — prix confirmé"
                elif status == "estimated":
                    line += " — prix estimé, à confirmer"
                elif reliability:
                    line += f" — {reliability}"
                if retrieved_at:
                    line += f" · récupéré le {retrieved_at}"
                if source:
                    safe_label = source_name.replace("[", "(").replace("]", ")")
                    line += f" ([{safe_label}]({source}))"
                st.markdown(line)
                evidence = item.get("price_evidence")
                if isinstance(evidence, str) and evidence.strip():
                    st.text(f"Extrait source : {evidence.strip()[:300]}")
                exchange_source = item.get("exchange_source_url")
                exchange_attribution = item.get("exchange_attribution_url")
                exchange_at = item.get("exchange_retrieved_at")
                original_amount = item.get("original_amount")
                original_currency = item.get("original_currency")
                if original_amount is not None and original_currency:
                    exchange_line = (
                        f"Conversion : {original_amount:g} {original_currency} → "
                        f"{_format_amount(price, currency)}"
                    )
                    if exchange_at:
                        exchange_line += f" · taux récupéré le {exchange_at}"
                    if exchange_source:
                        exchange_line += f" ([source du taux]({exchange_source}))"
                    if exchange_attribution:
                        exchange_line += f" · [Rates By Exchange Rate API]({exchange_attribution})"
                    st.caption(exchange_line)
        else:
            st.caption("Aucun prix explicite trouvé dans les sources.")
        if unknown:
            st.markdown("**Éléments sans prix explicite**")
            st.write(", ".join(str(name) for name in unknown[:30]))
        estimated_names = report.get("estimated_price_items") or []
        if estimated_names:
            st.markdown("**Prix estimés à confirmer**")
            st.write(", ".join(str(name) for name in estimated_names[:30]))
