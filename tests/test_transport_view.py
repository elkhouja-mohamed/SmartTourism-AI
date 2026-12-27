from streamlit.testing.v1 import AppTest


def test_transport_view_keeps_all_added_transport_platforms():
    app = AppTest.from_string(
        """
from frontend.components.transport_view import render_transport_search

render_transport_search()
"""
    ).run()

    assert not app.exception
    text = "\n".join(
        [item.value for item in app.markdown]
        + [item.value for item in app.info]
        + [button.label for button in app.button]
    )
    assert "Où rechercher un moyen de transport ?" in text
    assert "ONCF Voyages" in text
    assert "CTM" in text
    assert "marKoub" in text
    assert "Google Flights" in text
    assert "Rome2Rio" in text
    assert "Uber" in text
    assert "inDrive" in text
