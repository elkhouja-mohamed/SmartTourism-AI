"""Vue de conversation moderne entre l'utilisateur et l'agent IA."""

from collections.abc import Callable
from typing import Any

import streamlit as st

from frontend import api_client
from frontend.components.copy_button import copy_button

SUGGESTIONS: dict[str, str] = {
    "Que visiter à Marrakech ?": "Que visiter à Marrakech ?",
    "Planifie 3 jours à Paris": "Planifie 3 jours à Paris, que visiter et où manger ?",
    "Où manger à Lyon ?": "Où manger à Lyon ?",
    "Budget pour 5 jours à Rome ?": "Combien coûte un séjour de 5 jours à Rome ?",
}


def _render_message_details(details: dict[str, Any]) -> None:
    """Affiche les métadonnées structurées d'une réponse de l'agent."""
    places = details.get("places") or []
    if places:
        with st.expander(
            f"Lieux trouvés ({len(places)})",
            icon=":material/place:",
        ):
            for place in places:
                if not isinstance(place, dict):
                    continue
                name = place.get("name") or "Lieu sans nom"
                category = place.get("category") or "lieu"
                st.markdown(f"**{name}** · _{category}_")
                info: list[str] = []
                if place.get("address"):
                    info.append(str(place["address"]))
                if place.get("cuisine"):
                    info.append(f"Cuisine : {place['cuisine']}")
                if place.get("opening_hours"):
                    info.append(f"Horaires : {place['opening_hours']}")
                if info:
                    st.caption(" — ".join(info))
                if place.get("website"):
                    website = str(place["website"])
                    st.markdown(f"[Site web]({website})")

    steps = details.get("steps") or []
    intent = details.get("intent")
    confidence = details.get("confidence")
    if steps or intent:
        with st.expander("Détails de l'agent", icon=":material/route:"):
            if intent:
                confidence_text = (
                    f" · Confiance : {float(confidence):.0%}"
                    if isinstance(confidence, (int, float))
                    else ""
                )
                st.caption(f"Intention : {intent}{confidence_text}")
            for step in steps:
                st.markdown(f"- {step}")


def _render_message(message: dict[str, Any]) -> None:
    """Affiche un message utilisateur ou assistant dans une bulle dédiée."""
    role = str(message.get("role") or "assistant")
    content = str(message.get("content") or "")

    if role == "user":
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(content)
        return

    with st.chat_message("assistant", avatar=":material/travel_explore:"):
        if content.strip():
            st.markdown(content)
        else:
            st.warning("La réponse de l'agent est vide.")
        details = message.get("details")
        if isinstance(details, dict) and details:
            _render_message_details(details)
        if content.strip():
            copy_button(content, key=f"copy_message_{message.get('id')}")


def _render_welcome() -> None:
    """Affiche le message d'accueil et les suggestions de questions."""
    with st.container(border=True, key="chat_welcome"):
        st.markdown(
            "### :material/travel_explore: Bienvenue dans votre assistant de voyage"
        )
        st.write(
            "Posez votre question comme dans une conversation : lieux à visiter, "
            "itinéraire de séjour, restaurants ou estimation de budget. "
            "Je garde le contexte de nos échanges."
        )

    suggestion_key = "suggestion_choice"
    if suggestion_key not in st.session_state:
        st.session_state[suggestion_key] = None

    def _on_suggestion_change() -> None:
        selected = st.session_state.get(suggestion_key)
        if selected:
            st.session_state["pending_prompt"] = SUGGESTIONS.get(selected, selected)
            st.session_state[suggestion_key] = None

    st.caption("Essayez une question :")
    st.pills(
        "Exemples de questions touristiques",
        options=list(SUGGESTIONS),
        key=suggestion_key,
        label_visibility="collapsed",
        width="stretch",
        wrap=True,
        on_change=_on_suggestion_change,
    )


def _send_prompt(
    token: str,
    prompt: str,
    conversation_id: int | None,
    on_session_expired: Callable[[], None],
) -> None:
    """Envoie le message à l'agent, affiche l'indicateur de réflexion et gère les erreurs."""
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar=":material/travel_explore:"):
        created_new = False
        with st.status(
            ":shimmer[L'agent réfléchit…]",
            type="compact",
            expanded=False,
        ) as status:
            try:
                if conversation_id is None:
                    created = api_client.create_conversation(token)
                    conversation_id = int(created["id"])
                    created_new = True
                    st.session_state["conversation_id"] = conversation_id
                result = api_client.send_conversation_message(
                    token,
                    conversation_id,
                    prompt,
                )
            except api_client.ApiError as exc:
                if exc.status_code == 401:
                    on_session_expired()
                    return
                if created_new and conversation_id is not None:
                    try:
                        api_client.delete_conversation(token, conversation_id)
                    except api_client.ApiError:
                        pass
                    st.session_state["conversation_id"] = None
                status.update(label="Réponse indisponible", state="error")
                st.error(f"Impossible d'obtenir une réponse : {exc.message}")
                st.session_state["retry_prompt"] = prompt
                return
            except Exception as exc:  # noqa: BLE001 - message lisible pour l'utilisateur
                if created_new and conversation_id is not None:
                    try:
                        api_client.delete_conversation(token, conversation_id)
                    except api_client.ApiError:
                        pass
                    st.session_state["conversation_id"] = None
                status.update(label="Réponse indisponible", state="error")
                st.error(f"Erreur inattendue : {exc}")
                st.session_state["retry_prompt"] = prompt
                return

            assistant_message = (result or {}).get("assistant_message") or {}
            response_text = str(assistant_message.get("content") or "").strip()
            if not response_text:
                status.update(label="Réponse vide", state="error")
                st.warning(
                    "L'agent n'a renvoyé aucune réponse. Veuillez reformuler "
                    "votre demande ou réessayer."
                )
                st.session_state["retry_prompt"] = prompt
                return
            status.update(label="Réponse prête", state="complete")

    st.rerun()


def _render_retry_button() -> None:
    """Affiche un bouton pour relancer le dernier message en échec."""
    retry_prompt = st.session_state.get("retry_prompt")
    if not retry_prompt:
        return

    def _retry() -> None:
        st.session_state["pending_prompt"] = st.session_state.pop("retry_prompt", None)

    st.button(
        "Réessayer",
        icon=":material/refresh:",
        key="retry_message_button",
        on_click=_retry,
    )


def render_agent_chat(
    token: str,
    on_session_expired: Callable[[], None],
) -> None:
    """Affiche la conversation active, l'accueil et la zone de saisie."""
    conversation_id = st.session_state.get("conversation_id")
    conversation: dict[str, Any] | None = None
    messages: list[dict[str, Any]] = []

    if conversation_id is not None:
        try:
            conversation = api_client.get_conversation(token, conversation_id)
        except api_client.ApiError as exc:
            if exc.status_code == 401:
                on_session_expired()
                return
            if exc.status_code == 404:
                st.session_state["conversation_id"] = None
                st.session_state["conversation_notice"] = (
                    "Cette conversation n'existe plus."
                )
                st.rerun()
            st.error(exc.message)
            return
        messages = list((conversation or {}).get("messages") or [])

    notice = st.session_state.pop("conversation_notice", None)
    if notice:
        st.info(notice)

    if conversation:
        title = str(conversation.get("title") or "Conversation")
        st.markdown(f"### {title}")
    else:
        st.markdown("## Assistant de voyage")

    pending_prompt = st.session_state.pop("pending_prompt", None)
    if messages:
        with st.container(key="chat_thread"):
            for message in messages:
                _render_message(message)
    else:
        _render_welcome()

    typed_prompt = st.chat_input(
        "Écrivez votre message...",
        key=f"chat_input_{conversation_id or 'new'}",
        max_chars=4000,
        submit_mode="disable",
    )
    prompt = typed_prompt or pending_prompt
    if prompt:
        st.session_state.pop("retry_prompt", None)
        cleaned = str(prompt).strip()
        if not cleaned:
            st.warning("Veuillez saisir un message.")
        else:
            _send_prompt(
                token,
                cleaned,
                conversation_id,
                on_session_expired,
            )

    _render_retry_button()
