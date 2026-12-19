"""Tests de non-régression de l'interface Streamlit."""

from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parents[1] / "frontend" / "app.py")
USER = {
    "id": 1,
    "first_name": "Alice",
    "last_name": "Martin",
    "email": "alice@example.com",
}


def test_logout_does_not_fail_on_instantiated_nav_widget():
    with (
        patch("frontend.api_client.me", return_value=USER),
        patch("frontend.api_client.logout", return_value={"message": "ok"}),
        patch("frontend.api_client.get_history", return_value=[]),
    ):
        at = AppTest.from_file(APP_PATH)
        at.session_state["auth_token"] = "fake-token"
        at.run(timeout=20)
        assert not at.exception

        at.radio(key="nav").set_value("espace").run(timeout=20)
        assert not at.exception

        logout_button = next(
            button for button in at.button if button.label == "Se déconnecter"
        )
        logout_button.click().run(timeout=20)

        assert not at.exception
        assert at.session_state.get("auth_token") is None
