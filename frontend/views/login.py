"""Page de connexion."""

from collections.abc import Callable
from typing import Any

import streamlit as st

from frontend import api_client


def render_login(on_success: Callable[[dict[str, Any]], None]) -> None:
    """Affiche le formulaire de connexion et gère l'ouverture de session."""
    st.markdown("### Connexion")
    st.caption("Accédez à votre espace personnel et retrouvez votre historique de voyage.")

    with st.form("login_form"):
        email = st.text_input(
            "Adresse e-mail",
            placeholder="vous@exemple.com",
            autocomplete="email",
        )
        password = st.text_input(
            "Mot de passe",
            type="password",
            placeholder="Votre mot de passe",
            autocomplete="current-password",
        )
        submitted = st.form_submit_button(
            "Se connecter",
            type="primary",
            width="stretch",
        )

    if not submitted:
        return

    if not email.strip() or not password:
        st.warning("Veuillez renseigner votre adresse e-mail et votre mot de passe.")
        return

    try:
        data = api_client.login(email.strip(), password)
    except api_client.ApiError as exc:
        st.error(exc.message)
        return

    on_success(data)
