"""Vue de l'assistant conversationnel."""

from collections.abc import Callable

import streamlit as st

from frontend import api_client


def _render_result(data: dict) -> None:
    """Affiche la réponse structurée de l'agent."""
    st.subheader("Réponse de l'agent")
    st.write(data.get("response", ""))

    col_1, col_2, col_3 = st.columns(3)
    col_1.metric("Intention", data.get("intent", "-"))
    col_2.metric("Confiance", f"{data.get('confidence', 0):.2f}")
    col_3.metric("Source", data.get("analysis_source", "-"))

    places = data.get("places") or []
    if places:
        st.subheader("Lieux trouvés")
        for place in places:
            details = [f"**{place.get('name')}** ({place.get('category')})"]
            if place.get("address"):
                details.append(place["address"])
            if place.get("opening_hours"):
                details.append(f"Horaires : {place['opening_hours']}")
            if place.get("website"):
                details.append(f"[Site web]({place['website']})")
            st.markdown("- " + " — ".join(details))

    steps = data.get("steps") or []
    if steps:
        with st.expander("Étapes de l'agent"):
            for step in steps:
                st.write(f"• {step}")


def render_agent_chat(
    token: str,
    on_session_expired: Callable[[], None],
) -> None:
    """Affiche le formulaire de demande et le dernier résultat de l'agent."""
    st.markdown("## Assistant de voyage")
    st.caption(
        "Posez votre question : lieux à visiter, itinéraire, restaurants ou budget. "
        "Vos échanges sont enregistrés dans votre espace personnel."
    )

    with st.form("agent_form"):
        query = st.text_area(
            "Votre demande",
            placeholder=(
                "Ex : Planifie 3 jours à Marrakech, que visiter et où manger ?"
            ),
            height=100,
        )
        submitted = st.form_submit_button(
            "Demander à l'agent",
            type="primary",
        )

    if submitted:
        if not query.strip():
            st.warning("Veuillez saisir une demande.")
        else:
            try:
                with st.spinner("L'agent prépare sa réponse..."):
                    data = api_client.ask_agent(query.strip(), token)
            except api_client.ApiError as exc:
                if exc.status_code == 401:
                    on_session_expired()
                    return
                st.error(exc.message)
            else:
                st.session_state["last_agent_result"] = data

    data = st.session_state.get("last_agent_result")
    if data:
        st.divider()
        _render_result(data)
