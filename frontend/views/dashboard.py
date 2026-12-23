"""Tableau de bord : aperçu, activités récentes et accès rapides."""

from __future__ import annotations

from collections.abc import Callable
from html import escape
from typing import Any

import streamlit as st

from frontend import api_client
from frontend.components.budget_view import render_budget_summary
from frontend.components.feedback import render_api_error
from frontend.components.icons import lucide_icon
from frontend.components.itinerary import render_itinerary
from frontend.components.map_view import render_map

_ACTIVITY_LABELS = {
    "trip_planning": "Planification de séjour",
    "tourism_search": "Recherche de lieux",
    "restaurants": "Restaurants",
    "accommodations": "Hébergements",
    "activities": "Activités",
    "budget": "Budget",
    "general": "Échange général",
}


def _go_to(page: str, *, prompt: str | None = None) -> None:
    st.session_state["pending_nav"] = page
    if prompt:
        st.session_state["pending_prompt"] = prompt
    st.rerun()


def _render_latest_plan(plan: dict[str, Any], on_session_expired: Callable[[], None]) -> None:
    program = plan.get("program")
    if not isinstance(program, dict):
        return
    st.subheader("Dernier itinéraire")
    render_itinerary(program, show_sources=False)
    render_map(
        plan.get("places") or [],
        program,
        key="dashboard_map",
        height=380,
    )
    render_budget_summary(
        plan.get("budget_report"),
        fallback_currency=str(program.get("currency") or "MAD"),
        show_breakdown=False,
        detail_key="dashboard_budget_detail",
    )
    conversation_id = plan.get("conversation_id")
    if conversation_id and st.button(
        "Ouvrir la conversation associée",
        key="dashboard_open_plan_conversation",
    ):
        st.session_state["conversation_id"] = int(conversation_id)
        _go_to("agent")


def render_dashboard(
    token: str,
    user: dict[str, Any],
    on_session_expired: Callable[[], None],
) -> None:
    """Affiche le tableau de bord personnel de l'utilisateur connecté."""
    first_name = str(user.get("first_name") or "")
    st.markdown(
        f'<h2 class="page-heading">{lucide_icon("user-round", size=24)}'
        f"<span>Bonjour {escape(first_name)}</span></h2>",
        unsafe_allow_html=True,
    )
    st.caption(
        "Votre cockpit de voyage : activités récentes, dernier itinéraire et "
        "accès rapide aux fonctionnalités."
    )

    try:
        dashboard = api_client.get_dashboard(token)
    except api_client.ApiError as exc:
        if exc.status_code == 401:
            on_session_expired()
            return
        render_api_error(
            exc, prefix="Impossible de charger le tableau de bord : "
        )
        return

    stats = dashboard.get("stats") or {}
    col_1, col_2, col_3, col_4 = st.columns(4)
    col_1.metric("Conversations", int(stats.get("conversations") or 0))
    col_2.metric("Messages échangés", int(stats.get("messages") or 0))
    col_3.metric("Itinéraires planifiés", int(stats.get("trip_plans") or 0))
    col_4.metric("Destinations explorées", int(stats.get("destinations") or 0))

    st.subheader("Accès rapides")
    action_1, action_2, action_3, action_4 = st.columns(4)
    if action_1.button(
        "Planifier un séjour",
        width="stretch",
        key="dashboard_plan_trip",
    ):
        _go_to("planning")
    if action_2.button(
        "Poser une question",
        width="stretch",
        key="dashboard_ask_agent",
    ):
        _go_to("agent")
    if action_3.button(
        "Consulter le budget",
        width="stretch",
        key="dashboard_view_budget",
    ):
        _go_to("planning")
    if action_4.button(
        "Mon espace",
        width="stretch",
        key="dashboard_user_space",
    ):
        _go_to("espace")

    latest_plan = dashboard.get("latest_plan")
    if isinstance(latest_plan, dict) and latest_plan.get("program"):
        _render_latest_plan(latest_plan, on_session_expired)
    else:
        with st.container(border=True):
            st.markdown("### Prêt à préparer votre prochain voyage ?")
            st.write(
                "Décrivez votre destination, votre durée et votre budget : "
                "l'agent recherche les lieux, restaurants, hébergements et "
                "activités, puis construit un itinéraire cohérent."
            )
            if st.button(
                "Créer mon premier itinéraire",
                type="primary",
                key="dashboard_first_plan",
            ):
                _go_to("planning")

    history = dashboard.get("recent_history") or []
    conversations = dashboard.get("recent_conversations") or []

    left, right = st.columns([1.35, 1])
    with left:
        st.subheader("Dernières activités")
        if not history:
            st.info("Aucune activité enregistrée pour le moment.")
        for item in history:
            activity_type = str(item.get("activity_type") or "general")
            label = _ACTIVITY_LABELS.get(activity_type, activity_type)
            destination = item.get("destination")
            title = f"{label} — {destination}" if destination else label
            created_at = str(item.get("created_at") or "").replace("T", " ")[:16]
            with st.expander(f"{title} · {created_at}"):
                st.markdown("**Votre demande**")
                st.write(item.get("request") or "")
                st.markdown("**Réponse de l'agent**")
                st.write(item.get("response") or "")

    with right:
        st.subheader("Conversations récentes")
        if not conversations:
            st.info("Aucune conversation enregistrée.")
        for conversation in conversations:
            conversation_id = int(conversation.get("id"))
            title = str(conversation.get("title") or "Conversation")
            updated_at = str(conversation.get("updated_at") or "").replace("T", " ")[:16]
            if st.button(
                title,
                key=f"dashboard_open_conversation_{conversation_id}",
                width="stretch",
                help=f"Dernière activité : {updated_at}",
            ):
                st.session_state["conversation_id"] = conversation_id
                _go_to("agent")
