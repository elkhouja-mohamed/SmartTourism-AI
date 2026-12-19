"""Espace personnel : profil, statistiques et historique des interactions."""

from collections.abc import Callable

import streamlit as st

from frontend import api_client

_ACTIVITY_LABELS = {
    "trip_planning": "🗺️ Planification de séjour",
    "tourism_search": "📍 Recherche de lieux",
    "restaurants": "🍽️ Restaurants",
    "budget": "💰 Budget",
    "general": "💬 Échange général",
}


def render_user_space(
    token: str,
    user: dict,
    on_session_expired: Callable[[], None],
) -> None:
    """Affiche le profil et l'historique personnel de l'utilisateur connecté."""
    first_name = user.get("first_name", "")
    last_name = user.get("last_name", "")
    email = user.get("email", "")

    st.markdown(f"## Bonjour {first_name} 👋")
    st.caption("Retrouvez ici votre profil et toutes vos conversations avec l'agent.")

    with st.container(border=True):
        profile_col, info_col = st.columns([1, 2])
        profile_col.markdown(f"### {first_name} {last_name}")
        profile_col.caption(email)
        info_col.write(
            "Votre espace est strictement personnel : seules vos propres "
            "recherches et planifications sont visibles ici."
        )

    try:
        with st.spinner("Chargement de votre historique..."):
            history = api_client.get_history(token) or []
    except api_client.ApiError as exc:
        if exc.status_code == 401:
            on_session_expired()
            return
        st.error(exc.message)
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

        with st.expander(f"{title} · {created_at}"):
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
                    st.error(exc.message)
                else:
                    st.rerun()
