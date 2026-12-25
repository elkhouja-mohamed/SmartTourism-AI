"""Page Budget : estimation, dépenses par catégorie et budget restant."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import streamlit as st

from frontend import api_client
from frontend.components.budget_view import render_budget_summary
from frontend.components.feedback import render_api_error
from frontend.components.icons import lucide_icon
from frontend.views.trip_planning import CURRENCIES, normalize_plan


def _load_latest_plan(
    token: str,
    on_session_expired: Callable[[], None],
) -> dict[str, Any] | None:
    plan = st.session_state.get("last_plan")
    if isinstance(plan, dict) and plan.get("program"):
        return plan
    try:
        latest = api_client.get_latest_plan(token)
    except api_client.ApiError as exc:
        if exc.status_code == 401:
            on_session_expired()
            return None
        render_api_error(
            exc, prefix="Impossible de charger le dernier itinéraire : "
        )
        return None
    normalized = normalize_plan(latest)
    if normalized is not None:
        st.session_state["last_plan"] = normalized
    return normalized


def render_budget_page(
    token: str,
    user: dict[str, Any],
    on_session_expired: Callable[[], None],
) -> None:
    """Affiche le budget du dernier séjour et permet une estimation rapide."""
    st.markdown(
        f'<h2 class="page-heading">{lucide_icon("wallet", size=24)}'
        "<span>Budget de voyage</span></h2>",
        unsafe_allow_html=True,
    )
    st.caption(
        "Consultez le coût estimé, la ventilation par catégorie et le budget "
        "restant de votre dernier itinéraire."
    )

    plan = _load_latest_plan(token, on_session_expired)
    if plan is not None:
        program = plan.get("program") or {}
        destination = program.get("destination") or "votre séjour"
        st.markdown(f"### Séjour à {destination}")
        render_budget_summary(
            plan.get("budget_report"),
            fallback_currency=str(program.get("currency") or "MAD"),
            detail_key="budget_detail_latest",
        )
        conversation_id = plan.get("conversation_id")
        if conversation_id and st.button(
            "Ouvrir l'itinéraire complet",
            key="budget_open_planning",
        ):
            st.session_state["conversation_id"] = int(conversation_id)
            st.session_state["pending_nav"] = "planning"
            st.rerun()
    else:
        st.info(
            "Aucun itinéraire enregistré pour le moment. Utilisez le formulaire "
            "ci-dessous pour estimer un budget ou planifiez un séjour complet."
        )

    st.divider()
    st.subheader("Estimer un budget")
    with st.container(border=True), st.form("budget_estimate_form"):
        columns = st.columns([1.3, 0.65, 0.65, 0.85, 0.8])
        destination = columns[0].text_input(
            "Destination",
            placeholder="Marrakech, Paris...",
            key="budget_destination",
        )
        days = columns[1].number_input(
            "Durée (jours)",
            min_value=1,
            max_value=30,
            value=3,
            step=1,
            key="budget_days",
        )
        adults = columns[2].number_input(
            "Adultes",
            min_value=1,
            max_value=9,
            value=1,
            step=1,
        )
        budget_enabled = columns[3].checkbox(
            "Budget défini",
            value=True,
            key="budget_enabled",
        )
        currency = columns[4].selectbox(
            "Monnaie",
            options=CURRENCIES,
            key="budget_currency",
        )
        budget = st.number_input(
            "Budget disponible",
            min_value=0.0,
            max_value=10_000_000.0,
            value=2000.0,
            step=100.0,
            key="budget_amount",
        )
        date_columns = st.columns(2)
        check_in = date_columns[0].date_input("Arrivée (facultatif)", value=None)
        check_out = date_columns[1].date_input("Départ (facultatif)", value=None)
        submitted = st.form_submit_button(
            "Estimer le budget",
            type="primary",
            key="budget_estimate_submit",
            width="stretch",
        )

    if submitted:
        cleaned = destination.strip()
        stay_days = (check_out - check_in).days if check_in and check_out else int(days)
        if (check_in is None) != (check_out is None):
            st.warning("Renseignez les deux dates ou aucune.")
        elif check_in and check_out and stay_days != int(days):
            st.warning("La durée doit correspondre au nombre de nuits entre ces dates.")
        elif len(cleaned) < 2:
            st.warning("Veuillez saisir une destination valide.")
        else:
            with st.spinner("Calcul de l'estimation budgétaire..."):
                try:
                    result = api_client.estimate_budget(
                        token,
                        destination=cleaned,
                        days=int(days),
                        adults=int(adults),
                        budget=float(budget) if budget_enabled else None,
                        currency=currency,
                        check_in_date=check_in.isoformat() if check_in else None,
                        check_out_date=check_out.isoformat() if check_out else None,
                    )
                except api_client.ApiError as exc:
                    if exc.status_code == 401:
                        on_session_expired()
                        return
                    render_api_error(exc, prefix="Estimation impossible : ")
                else:
                    agent = result.get("agent") or {}
                    report = result.get("budget_report") or agent.get(
                        "budget_report"
                    )
                    st.session_state["last_budget_estimate"] = {
                        "report": report,
                        "response": agent.get("response") or "",
                        "currency": currency,
                    }
                    conversation = result.get("conversation") or {}
                    if conversation.get("id"):
                        st.session_state["conversation_id"] = int(
                            conversation["id"]
                        )
                    st.rerun()

    estimate = st.session_state.get("last_budget_estimate")
    if isinstance(estimate, dict):
        st.markdown("### Résultat de l'estimation")
        report = estimate.get("report")
        if isinstance(report, dict) and report:
            render_budget_summary(
                report,
                fallback_currency=str(estimate.get("currency") or "MAD"),
                detail_key="budget_detail_estimate",
            )
        response = str(estimate.get("response") or "").strip()
        if response:
            with st.expander("Réponse détaillée de l'agent"):
                st.markdown(response)
