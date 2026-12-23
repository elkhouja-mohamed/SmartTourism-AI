"""Affichage compact et cohérent des erreurs d'API dans l'interface."""

from __future__ import annotations

from html import escape

import streamlit as st

from frontend import api_client


def _render_connection_error(message: str) -> None:
    st.markdown(
        f'<p class="connection-error" role="alert">{escape(message)}</p>',
        unsafe_allow_html=True,
    )


def render_api_error(exc: api_client.ApiError, *, prefix: str = "") -> None:
    """Affiche une erreur d'API, en petit format si la connexion est absente."""
    message = f"{prefix}{exc.message}"
    if exc.message == api_client.CONNECTION_ERROR_MESSAGE:
        _render_connection_error(message)
        return
    st.error(message)


def render_error_message(message: str) -> None:
    """Affiche un message d'erreur, en petit format s'il signale une connexion absente."""
    if api_client.CONNECTION_ERROR_MESSAGE in message:
        _render_connection_error(message)
        return
    st.error(message)
