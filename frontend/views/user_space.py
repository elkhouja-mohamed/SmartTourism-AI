"""Espace personnel : profil, statistiques et historique des interactions."""

from collections.abc import Callable
from html import escape

import streamlit as st

from frontend import api_client
from frontend.components.feedback import render_api_error
from frontend.components.icons import lucide_icon

_ACTIVITY_LABELS = {
    "trip_planning": "Planification de séjour",
    "tourism_search": "Recherche de lieux",
    "restaurants": "Restaurants",
    "accommodations": "Hébergements",
    "activities": "Activités",
    "budget": "Budget",
    "general": "Échange général",
}


def _render_profile_forms(
    token: str,
    user: dict,
    on_session_expired: Callable[[], None],
) -> None:
    """Formulaires de mise à jour du profil et du mot de passe."""
    with st.expander(
        "Modifier mes informations personnelles",
        key="profile_edit_expander",
    ):
        with st.form("profile_update_form"):
            col_1, col_2 = st.columns(2)
            first_name = col_1.text_input(
                "Prénom",
                value=str(user.get("first_name") or ""),
                max_chars=100,
            )
            last_name = col_2.text_input(
                "Nom",
                value=str(user.get("last_name") or ""),
                max_chars=100,
            )
            email = st.text_input(
                "Adresse e-mail",
                value=str(user.get("email") or ""),
                max_chars=320,
            )
            submitted = st.form_submit_button(
                "Enregistrer le profil",
                type="primary",
                key="profile_update_submit",
            )
        if submitted:
            if not first_name.strip() or not last_name.strip() or not email.strip():
                st.warning("Tous les champs du profil sont obligatoires.")
            else:
                try:
                    result = api_client.update_profile(
                        token,
                        first_name=first_name.strip(),
                        last_name=last_name.strip(),
                        email=email.strip(),
                    )
                except api_client.ApiError as exc:
                    if exc.status_code == 401:
                        on_session_expired()
                        return
                    render_api_error(exc)
                else:
                    st.session_state["auth_user"] = result.get("user") or user
                    st.success(result.get("message") or "Profil mis à jour.")
                    st.rerun()

    with st.expander("Changer mon mot de passe", key="password_change_expander"):
        with st.form("password_change_form"):
            current_password = st.text_input(
                "Mot de passe actuel",
                type="password",
                autocomplete="current-password",
            )
            new_col_1, new_col_2 = st.columns(2)
            new_password = new_col_1.text_input(
                "Nouveau mot de passe",
                type="password",
                autocomplete="new-password",
            )
            confirm_password = new_col_2.text_input(
                "Confirmer le nouveau mot de passe",
                type="password",
                autocomplete="new-password",
            )
            submitted = st.form_submit_button(
                "Mettre à jour le mot de passe",
                key="password_change_submit",
            )
        if submitted:
            if len(new_password) < 8:
                st.warning("Le nouveau mot de passe doit contenir au moins 8 caractères.")
            elif new_password != confirm_password:
                st.warning("Les nouveaux mots de passe ne correspondent pas.")
            else:
                try:
                    result = api_client.change_password(
                        token,
                        current_password=current_password,
                        new_password=new_password,
                        confirm_new_password=confirm_password,
                    )
                except api_client.ApiError as exc:
                    if exc.status_code == 401:
                        # Un 401 peut signaler un mot de passe actuel incorrect
                        # ou une session expirée : on distingue par le message.
                        if exc.message and "mot de passe" in exc.message.lower():
                            render_api_error(exc)
                        else:
                            on_session_expired()
                        return
                    render_api_error(exc)
                else:
                    st.success(result.get("message") or "Mot de passe mis à jour.")
                    st.rerun()


def render_user_space(
    token: str,
    user: dict,
    on_session_expired: Callable[[], None],
) -> None:
    """Affiche le profil et l'historique personnel de l'utilisateur connecté."""
    first_name = user.get("first_name", "")
    last_name = user.get("last_name", "")
    email = user.get("email", "")

    st.markdown(
        f'<h2 class="page-heading">{lucide_icon("user-round", size=24)}'
        f"<span>Bonjour {escape(str(first_name))}</span></h2>",
        unsafe_allow_html=True,
    )
    st.caption("Retrouvez ici votre profil et toutes vos conversations avec l'agent.")

    with st.container(border=True):
        profile_col, info_col = st.columns([1, 2])
        profile_col.markdown(f"### {first_name} {last_name}")
        profile_col.caption(email)
        info_col.write(
            "Votre espace est strictement personnel : seules vos propres "
            "recherches et planifications sont visibles ici."
        )

    _render_profile_forms(token, user, on_session_expired)

    try:
        with st.spinner("Chargement de votre historique..."):
            history = api_client.get_history(token) or []
    except api_client.ApiError as exc:
        if exc.status_code == 401:
            on_session_expired()
            return
        render_api_error(exc)
        return

    trips = [item for item in history if item.get("activity_type") == "trip_planning"]
    destinations = sorted(
        {item.get("destination") for item in history if item.get("destination")}
    )

    col_1, col_2, col_3 = st.columns(3)
    col_1.metric("Interactions enregistrées", len(history))
    col_2.metric("Itinéraires planifiés", len(trips))
    col_3.metric("Destinations explorées", len(destinations))

    st.subheader("Mon historique")
    if not history:
        st.info(
            "Aucune interaction enregistrée pour le moment. "
            "Rendez-vous dans l'onglet « Assistant » pour poser votre première question."
        )
        return

    activity_types = sorted(
        {item.get("activity_type", "general") for item in history}
    )
    selected_type = st.selectbox(
        "Filtrer par type d'activité",
        options=["Tous", *activity_types],
        format_func=lambda value: (
            "Tous" if value == "Tous" else _ACTIVITY_LABELS.get(value, value)
        ),
    )
    filtered = (
        history
        if selected_type == "Tous"
        else [
            item
            for item in history
            if item.get("activity_type", "general") == selected_type
        ]
    )

    if not filtered:
        st.info("Aucune interaction pour ce filtre.")
        return

    for item in filtered:
        activity_type = item.get("activity_type", "general")
        label = _ACTIVITY_LABELS.get(activity_type, activity_type)
        destination = item.get("destination")
        created_at = str(item.get("created_at", "")).replace("T", " ")[:16]
        title = f"{label} — {destination}" if destination else label
        icon_activity = (
            activity_type if activity_type in _ACTIVITY_LABELS else "general"
        )

        with st.expander(
            f"{title} · {created_at}",
            key=f"history_item_{icon_activity}_{item.get('id')}",
        ):
            st.markdown("**Votre demande**")
            st.write(item.get("request", ""))
            st.markdown("**Réponse de l'agent**")
            st.write(item.get("response", ""))

            if st.button(
                "Supprimer cette entrée",
                key=f"delete_history_{item.get('id')}",
            ):
                try:
                    api_client.delete_history_item(token, int(item["id"]))
                except api_client.ApiError as exc:
                    if exc.status_code == 401:
                        on_session_expired()
                        return
                    render_api_error(exc)
                else:
                    st.rerun()
