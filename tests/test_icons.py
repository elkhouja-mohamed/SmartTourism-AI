from frontend.components.icons import lucide_icon
from frontend.views.agent_chat import _place_card_html


def test_external_link_icon_is_registered_and_rendered_in_chat_place_card():
    icon = lucide_icon("external-link", size=13)
    html = _place_card_html(
        {
            "name": "Musée",
            "website": "https://museum.example/",
            "source_url": "https://source.example/museum",
        }
    )

    assert 'class="lucide lucide-external-link"' in icon
    assert 'class="lucide lucide-external-link"' in html
    assert 'href="https://museum.example/"' in html
