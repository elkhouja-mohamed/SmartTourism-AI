"""Page de planification de voyage : formulaire structuré et itinéraire."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from html import escape
from typing import Any

import streamlit as st

from frontend import api_client
from frontend.components.budget_view import render_budget_summary
from frontend.components.feedback import render_api_error
from frontend.components.icons import lucide_icon
from frontend.components.itinerary import render_itinerary
from frontend.components.map_view import render_map
from frontend.components.response_formatter import render_response_html

INTEREST_OPTIONS = [
    "Culture",
    "Histoire",
    "Gastronomie",
    "Nature",
    "Plage",
    "Shopping",
    "Vie nocturne",
    "Famille",
    "Aventure",
    "Architecture",
]
CONSTRAINT_OPTIONS = [
    "Petit budget",
    "Sans voiture",
    "Végétarien",
    "Halal",
    "Sans gluten",
    "Accessible",
    "Familial",
]
CURRENCIES = ["MAD", "EUR", "USD", "GBP", "CHF", "CAD"]


def normalize_plan(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Uniformise la réponse de planification et le dernier plan enregistré."""
    if not isinstance(data, dict):
        return None
    if data.get("found") is False:
        return None
    conversation = data.get("conversation") or {}
    agent = data.get("agent") or {}
    conversation_id = data.get("conversation_id") or conversation.get("id")
    program = data.get("program") or agent.get("program")
    if not isinstance(program, dict):
        return None
    return {
        "conversation_id": conversation_id,
        "title": conversation.get("title") or "Itinéraire",
        "program": program,
        "budget_report": data.get("budget_report") or agent.get("budget_report"),
        "budget_validation": data.get("budget_validation")
        or agent.get("budget_validation"),
        "budget_alternatives": data.get("budget_alternatives")
        or agent.get("budget_alternatives"),
        "places": data.get("places") or agent.get("places") or [],
        "steps": data.get("steps") or agent.get("steps") or [],
        "response": agent.get("response") or "",
        "entities": data.get("entities") or agent.get("entities") or {},
    }


def _render_planning_hero() -> None:
    """Affiche le bandeau d'introduction de la page de planification."""
    st.markdown(
        f"""
        <div class="planning-hero">
          <div class="planning-hero-badge">{lucide_icon("compass", size=26)}</div>
          <div class="planning-hero-text">
            <h2 class="planning-hero-title">Planification de voyage</h2>
            <p class="planning-hero-subtitle">
              Renseignez votre destination, la durée et vos préférences :
              l'agent sélectionne les outils adaptés et construit un programme
              cohérent, carte et budget inclus.
            </p>
            <div class="planning-hero-chips">
              <span class="planning-chip">Itinéraire jour par jour</span>
              <span class="planning-chip">Carte interactive</span>
              <span class="planning-chip">Estimation budgétaire</span>
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_how_it_works() -> None:
    """Affiche les étapes de fonctionnement lorsqu'aucun plan n'existe encore."""
    st.markdown(
        """
        <div class="planning-steps-grid">
          <div class="planning-step-card">
            <div class="planning-step-number">1</div>
            <div class="planning-step-title">Décrivez votre séjour</div>
            <p class="planning-step-text">
              Indiquez la destination, la durée, votre budget et vos envies :
              culture, gastronomie, nature ou contraintes particulières.
            </p>
          </div>
          <div class="planning-step-card">
            <div class="planning-step-number">2</div>
            <div class="planning-step-title">L'agent explore et organise</div>
            <p class="planning-step-text">
              Il interroge les sources touristiques, sélectionne les lieux
              adaptés et répartit les visites jour après jour.
            </p>
          </div>
          <div class="planning-step-card">
            <div class="planning-step-number">3</div>
            <div class="planning-step-title">Explorez votre itinéraire</div>
            <p class="planning-step-text">
              Consultez le programme, la carte interactive et l'estimation
              budgétaire, puis affinez votre séjour dans l'assistant.
            </p>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _format_budget(value: Any, currency: str) -> str:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return "—"
    text = f"{amount:,.0f}".replace(",", " ") if amount.is_integer() else (
        f"{amount:,.2f}".replace(",", " ")
    )
    return f"{text} {currency}".strip()


def _render_plan_header(plan: dict[str, Any], program: dict[str, Any]) -> None:
    """Affiche l'en-tête de résultat avec les indicateurs clés du séjour."""
    destination = str(program.get("destination") or "votre séjour")
    days = program.get("days") or len(program.get("items") or [])
    currency = str(program.get("currency") or "MAD")
    budget = program.get("budget")
    places = plan.get("places") or []
    items = program.get("items") or []

    pills: list[str] = [
        f'<span class="planning-meta-pill">{escape(str(days))} jour(s)</span>'
    ]
    if budget is not None:
        pills.append(
            '<span class="planning-meta-pill">Budget '
            f"{escape(_format_budget(budget, currency))}</span>"
        )
    if isinstance(places, list) and places:
        pills.append(
            f'<span class="planning-meta-pill">{len(places)} lieu(x)</span>'
        )
    if isinstance(items, list) and items:
        pills.append(
            f'<span class="planning-meta-pill">{len(items)} étape(s)</span>'
        )

    header_left, header_right = st.columns(
        [3.4, 1],
        gap="medium",
        vertical_alignment="center",
    )
    with header_left:
        st.markdown(
            '<div class="planning-result-hero">'
            f'<h2 class="planning-result-title">Votre itinéraire à '
            f"{escape(destination)}</h2>"
            f'<div class="planning-result-meta">{"".join(pills)}</div>'
            "</div>",
            unsafe_allow_html=True,
        )
    with header_right:
        conversation_id = plan.get("conversation_id")
        if conversation_id and st.button(
            "Continuer dans l'assistant",
            key="planning_continue_chat",
            width="stretch",
        ):
            st.session_state["conversation_id"] = int(conversation_id)
            st.session_state["pending_nav"] = "agent"
            st.rerun()


def _render_plan(plan: dict[str, Any]) -> None:
    program = plan.get("program") or {}
    _render_plan_header(plan, program)

    tab_itinerary, tab_map, tab_budget, tab_response = st.tabs(
        ["Itinéraire", "Carte interactive", "Budget", "Réponse de l'agent"]
    )

    with tab_itinerary:
        render_itinerary(program, source_key="planning_itinerary_sources")

    with tab_map:
        render_map(
            plan.get("places") or [],
            program,
            key="planning_map",
            height=540,
        )

    with tab_budget:
        render_budget_summary(
            plan.get("budget_report"),
            fallback_currency=str(program.get("currency") or "MAD"),
            detail_key="planning_budget_detail",
        )
        alternatives = plan.get("budget_alternatives") or {}
        if isinstance(alternatives, dict) and alternatives.get("applied"):
            changes = alternatives.get("changes") or []
            savings = alternatives.get("estimated_savings")
            currency = str(alternatives.get("currency") or program.get("currency") or "MAD")
            st.success(
                f"Optimisation automatique appliquée : {len(changes)} changement(s)"
                + (
                    f", économie estimée {float(savings):g} {currency}"
                    if savings is not None
                    else ""
                )
            )
            for change in changes[:8]:
                if not isinstance(change, dict):
                    continue
                day = change.get("day")
                previous = change.get("previous") or "aucun"
                replacement = change.get("new") or "supprimé"
                st.caption(
                    f"Jour {day} · {change.get('slot')} : "
                    f"{previous} → {replacement}"
                )
        if isinstance(alternatives, dict) and alternatives.get("needed"):
            st.markdown(
                '<div class="planning-section-title">Alternatives proposées</div>',
                unsafe_allow_html=True,
            )
            for alternative in alternatives.get("alternatives") or []:
                if isinstance(alternative, dict):
                    description = (
                        alternative.get("description")
                        or alternative.get("action")
                        or ""
                    )
                    if str(description).strip():
                        st.markdown(
                            '<div class="planning-alternative">'
                            f'{lucide_icon("lightbulb", size=16)}'
                            f"<span>{escape(str(description))}</span></div>",
                            unsafe_allow_html=True,
                        )

    with tab_response:
        response = str(plan.get("response") or "").strip()
        if response:
            st.markdown(
                f'<div class="resp-content">{render_response_html(response)}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.info("Aucune réponse textuelle de l'agent n'est disponible.")


def _render_planning_form() -> tuple[
    bool,
    str,
    int,
    str,
    bool,
    float,
    list[str],
    list[str],
    int,
    date | None,
    date | None,
]:
    """Affiche le formulaire structuré et retourne les valeurs saisies."""
    saved_currency = st.session_state.get("planning_currency", "MAD")
    with st.container(key="planning_form_card"), st.form("trip_planning_form"):
        st.markdown(
            '<div class="planning-form-step">'
            '<span class="planning-step-number">1</span>'
            '<div><div class="planning-form-step-title">Votre voyage</div>'
            '<div class="planning-form-step-hint">Définissez le cadre de votre séjour</div>'
            "</div></div>",
            unsafe_allow_html=True,
        )
        row_1 = st.columns([1.35, 0.65, 0.65, 0.8], gap="medium")
        destination = row_1[0].text_input(
            "Destination",
            placeholder="Marrakech, Paris, Rome...",
            value=st.session_state.get("planning_destination", ""),
        )
        days = row_1[1].number_input(
            "Durée (jours)",
            min_value=1,
            max_value=30,
            value=int(st.session_state.get("planning_days", 3)),
            step=1,
        )
        adults = row_1[2].number_input(
            "Adultes",
            min_value=1,
            max_value=9,
            value=int(st.session_state.get("planning_adults", 1)),
            step=1,
            help="Utilisé pour rechercher les tarifs d’hébergement adaptés.",
        )
        currency = row_1[3].selectbox(
            "Devise",
            options=CURRENCIES,
            index=CURRENCIES.index(saved_currency)
            if saved_currency in CURRENCIES
            else 0,
        )

        row_2 = st.columns(
            [0.9, 1.1],
            gap="medium",
            vertical_alignment="bottom",
        )
        budget_enabled = row_2[0].checkbox(
            "Fixer un budget",
            value=bool(st.session_state.get("planning_budget_enabled", True)),
        )
        budget = row_2[1].number_input(
            "Budget maximal",
            min_value=0.0,
            max_value=10_000_000.0,
            value=float(st.session_state.get("planning_budget", 2000.0)),
            step=100.0,
            disabled=not budget_enabled,
        )

        st.markdown(
            '<div class="planning-form-subhead">Dates du séjour'
            '<span>Facultatif · utile pour vérifier les tarifs d’hébergement</span>'
            "</div>",
            unsafe_allow_html=True,
        )
        date_columns = st.columns(2, gap="medium")
        check_in = date_columns[0].date_input(
            "Arrivée",
            value=st.session_state.get("planning_check_in"),
            key="planning_check_in_input",
        )
        check_out = date_columns[1].date_input(
            "Départ",
            value=st.session_state.get("planning_check_out"),
            key="planning_check_out_input",
        )
        st.markdown(
            '<p class="planning-form-note">'
            "Sans dates, les offres dépendantes de la disponibilité ne peuvent pas être confirmées."
            "</p>",
            unsafe_allow_html=True,
        )

        st.markdown(
            '<div class="planning-form-divider"></div>'
            '<div class="planning-form-step">'
            '<span class="planning-step-number">2</span>'
            '<div><div class="planning-form-step-title">Vos préférences</div>'
            '<div class="planning-form-step-hint">'
            "Centres d'intérêt et contraintes de voyage"
            "</div></div></div>",
            unsafe_allow_html=True,
        )
        col_pref_1, col_pref_2 = st.columns(2, gap="medium")
        interests = col_pref_1.multiselect(
            "Préférences touristiques",
            options=INTEREST_OPTIONS,
            default=[
                value
                for value in st.session_state.get("planning_interests", [])
                if value in INTEREST_OPTIONS
            ],
        )
        constraints = col_pref_2.multiselect(
            "Contraintes",
            options=CONSTRAINT_OPTIONS,
            default=[
                value
                for value in st.session_state.get("planning_constraints", [])
                if value in CONSTRAINT_OPTIONS
            ],
        )
        submitted = st.form_submit_button(
            "Générer mon itinéraire",
            type="primary",
            key="planning_submit",
            width="stretch",
        )
    return (
        submitted,
        destination,
        int(days),
        currency,
        bool(budget_enabled),
        float(budget),
        list(interests),
        list(constraints),
        int(adults),
        check_in,
        check_out,
    )


def render_trip_planning(
    token: str,
    user: dict[str, Any],
    on_session_expired: Callable[[], None],
) -> None:
    """Affiche le formulaire de planification et le résultat généré."""
    _render_planning_hero()

    (
        submitted,
        destination,
        days,
        currency,
        budget_enabled,
        budget,
        interests,
        constraints,
        adults,
        check_in,
        check_out,
    ) = _render_planning_form()

    if submitted:
        cleaned_destination = destination.strip()
        stay_days = (check_out - check_in).days if check_in and check_out else days
        if (check_in is None) != (check_out is None):
            st.warning("Renseignez les deux dates, arrivée et départ, ou aucune.")
        elif check_in and check_out and stay_days != days:
            st.warning(
                f"La durée saisie ({days} jours) ne correspond pas aux dates "
                f"({stay_days} jours). Ajustez l'une des valeurs."
            )
        elif len(cleaned_destination) < 2:
            st.warning("Veuillez saisir une destination valide (2 caractères minimum).")
        else:
            st.session_state["planning_destination"] = cleaned_destination
            st.session_state["planning_days"] = days
            st.session_state["planning_currency"] = currency
            st.session_state["planning_budget_enabled"] = budget_enabled
            st.session_state["planning_budget"] = budget
            st.session_state["planning_interests"] = interests
            st.session_state["planning_constraints"] = constraints
            st.session_state["planning_adults"] = adults
            with st.spinner("L'agent prépare votre itinéraire..."):
                try:
                    result = api_client.plan_trip(
                        token,
                        destination=cleaned_destination,
                        days=days,
                        adults=adults,
                        budget=budget if budget_enabled else None,
                        currency=currency,
                        interests=interests,
                        constraints=constraints,
                        check_in_date=check_in.isoformat() if check_in else None,
                        check_out_date=check_out.isoformat() if check_out else None,
                    )
                except api_client.ApiError as exc:
                    if exc.status_code == 401:
                        on_session_expired()
                        return
                    render_api_error(
                        exc, prefix="Planification impossible : "
                    )
                else:
                    normalized = normalize_plan(result)
                    if normalized is None:
                        st.warning(
                            "L'agent n'a pas pu produire d'itinéraire. "
                            "Réessayez ou précisez la destination."
                        )
                    else:
                        st.session_state["last_plan"] = normalized
                        st.session_state["conversation_id"] = normalized.get(
                            "conversation_id"
                        )
                        st.rerun()

    plan = st.session_state.get("last_plan")
    if plan is None:
        try:
            latest = api_client.get_latest_plan(token)
        except api_client.ApiError as exc:
            if exc.status_code == 401:
                on_session_expired()
                return
            latest = None
        else:
            plan = normalize_plan(latest)
            if plan is not None:
                st.session_state["last_plan"] = plan

    if plan is not None:
        st.markdown('<div class="planning-section-divider"></div>', unsafe_allow_html=True)
        _render_plan(plan)
    else:
        st.markdown(
            '<div class="planning-how-title">Comment ça marche ?</div>',
            unsafe_allow_html=True,
        )
        _render_how_it_works()
