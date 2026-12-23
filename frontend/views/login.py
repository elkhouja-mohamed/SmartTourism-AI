"""Page de connexion."""

from collections.abc import Callable
from typing import Any

import streamlit as st

from frontend import api_client
from frontend.components.feedback import render_api_error
from frontend.components.icons import lucide_icon


def render_login(on_success: Callable[[dict[str, Any]], None]) -> None:
    """Affiche le formulaire de connexion et gère l'ouverture de session."""
    st.markdown(
        """
        <div class="auth-form-heading">
          <h2>Bon retour parmi nous</h2>
          <p>Connectez-vous pour retrouver vos itinéraires et votre espace voyage.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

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
            key="login_submit",
        )
        st.markdown(
            f'<p class="auth-form-note">{lucide_icon("shield-check")}'
            "<span>Connexion sécurisée · Vos données restent confidentielles.</span></p>",
            unsafe_allow_html=True,
        )

    if not submitted:
        return

    if not email.strip() or not password:
        st.error("Veuillez renseigner votre adresse e-mail et votre mot de passe.")
        return

    try:
        data = api_client.login(email.strip(), password)
    except api_client.ApiError as exc:
        render_api_error(exc)
        return

    on_success(data)
