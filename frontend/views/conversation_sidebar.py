"""Barre latérale listant les conversations personnelles de l'utilisateur."""

from collections.abc import Callable

import streamlit as st

from frontend import api_client
from frontend.components.feedback import render_api_error, render_error_message


def _start_new_conversation() -> None:
    st.session_state["conversation_id"] = None
    st.session_state.pop("pending_prompt", None)
    st.session_state.pop("retry_prompt", None)
    st.session_state.pop("conversation_error", None)
    st.session_state.pop("suggestion_choice", None)


def _open_conversation(conversation_id: int) -> None:
    st.session_state["conversation_id"] = conversation_id
    st.session_state.pop("pending_prompt", None)
    st.session_state.pop("retry_prompt", None)
    st.session_state.pop("conversation_error", None)
    st.session_state.pop("suggestion_choice", None)


def _delete_conversation(
    token: str,
    conversation_id: int,
    on_session_expired: Callable[[], None],
) -> None:
    try:
        api_client.delete_conversation(token, conversation_id)
    except api_client.ApiError as exc:
        if exc.status_code == 401:
            on_session_expired()
            return
        st.session_state["conversation_error"] = (
            f"Suppression impossible : {exc.message}"
        )
        return

    if st.session_state.get("conversation_id") == conversation_id:
        st.session_state["conversation_id"] = None
        st.session_state.pop("pending_prompt", None)
        st.session_state.pop("retry_prompt", None)


def render_conversation_sidebar(
    token: str,
    on_session_expired: Callable[[], None],
) -> None:
    """Affiche le bouton de création et la liste des conversations récentes."""
    st.button(
        "Nouvelle conversation",
        width="stretch",
        key="new_conversation_button",
        on_click=_start_new_conversation,
    )

    try:
        conversations = api_client.get_conversations(token)
    except api_client.ApiError as exc:
        if exc.status_code == 401:
            on_session_expired()
            return
        render_api_error(exc)
        return

    error = st.session_state.pop("conversation_error", None)
    if error:
        render_error_message(error)

    st.caption("Conversations récentes")
    if not conversations:
        st.caption("Aucune conversation enregistrée pour le moment.")
        return

    active_id = st.session_state.get("conversation_id")
    with st.container(gap=None):
        for conversation in conversations:
            conversation_id = int(conversation["id"])
            title = str(conversation.get("title") or "Conversation")
            is_active = conversation_id == active_id
            label = f"**{title}**" if is_active else title
            title_col, delete_col = st.columns(
                [0.84, 0.16],
                vertical_alignment="center",
            )
            title_col.button(
                label,
                type="tertiary",
                width="stretch",
                wrap=False,
                key=f"open_conversation_{conversation_id}",
                help=title,
                on_click=_open_conversation,
                args=(conversation_id,),
            )
            delete_col.button(
                "",
                width="stretch",
                key=f"delete_conversation_{conversation_id}",
                help="Supprimer cette conversation",
                on_click=_delete_conversation,
                args=(token, conversation_id, on_session_expired),
            )
