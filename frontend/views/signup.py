"""Page de création de compte (Sign Up)."""

import re
from collections.abc import Callable
from typing import Any

import streamlit as st

from frontend import api_client
from frontend.components.feedback import render_api_error

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def render_signup(on_success: Callable[[dict[str, Any]], None]) -> None:
    """Affiche le formulaire d'inscription et crée le compte."""
    st.markdown(
        """
        <div class="auth-form-heading">
          <h2>Créer votre espace voyage</h2>
          <p>Quelques secondes suffisent pour préparer vos prochains voyages.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("signup_form"):
        name_col_1, name_col_2 = st.columns(2)
        first_name = name_col_1.text_input(
            "Prénom",
            placeholder="Amine",
            autocomplete="given-name",
        )
        last_name = name_col_2.text_input(
            "Nom",
            placeholder="El Amrani",
            autocomplete="family-name",
        )
        email = st.text_input(
            "Adresse e-mail",
            placeholder="vous@exemple.com",
            autocomplete="email",
        )
        password_col_1, password_col_2 = st.columns(2)
        password = password_col_1.text_input(
            "Mot de passe",
            type="password",
            placeholder="8 caractères minimum",
            autocomplete="new-password",
        )
        confirm_password = password_col_2.text_input(
            "Confirmer le mot de passe",
            type="password",
            placeholder="Répétez le mot de passe",
            autocomplete="new-password",
        )
        st.caption("Le mot de passe doit contenir au moins 8 caractères.")
        submitted = st.form_submit_button(
            "Créer mon compte",
            type="primary",
            width="stretch",
            key="signup_submit",
        )

    if not submitted:
        return

    first_name = first_name.strip()
    last_name = last_name.strip()
    email = email.strip()
    if not first_name or not last_name:
        st.warning("Le prénom et le nom sont obligatoires.")
        return
    if not _EMAIL_PATTERN.match(email):
        st.warning("Veuillez saisir une adresse e-mail valide.")
        return
    if len(password) < 8:
        st.warning("Le mot de passe doit contenir au moins 8 caractères.")
        return
    if password != confirm_password:
        st.warning("Les deux mots de passe ne correspondent pas.")
        return

    try:
        data = api_client.signup(
            first_name=first_name,
            last_name=last_name,
            email=email,
            password=password,
            confirm_password=confirm_password,
        )
    except api_client.ApiError as exc:
        render_api_error(exc)
        return

    on_success(data)
