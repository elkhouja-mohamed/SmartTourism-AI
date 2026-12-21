from frontend.components.itinerary import (
    _day_card_html,
    _place_card_html,
    program_sources,
)


def test_place_card_escapes_html_and_rejects_unsafe_links():
    html = _place_card_html(
        {
            "name": "<script>alert(1)</script>",
            "category": "restaurant",
            "address": "Rue <b>Test</b>",
            "price": 120,
            "price_currency": "MAD",
            "website": "javascript:alert(1)",
            "source_url": "data:text/html,<script>alert(1)</script>",
        }
    )

    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "Rue &lt;b&gt;Test&lt;/b&gt;" in html
    assert "Prix : 120 MAD" in html
    assert "javascript:" not in html
    assert "data:text/html" not in html


def test_place_card_keeps_safe_website_and_source_links():
    html = _place_card_html(
        {
            "name": "Jardin Majorelle",
            "category": "attraction",
            "website": "https://jardinmajorelle.com",
            "source_name": "OpenStreetMap",
            "source_url": "https://www.openstreetmap.org/node/1",
        }
    )

    assert 'href="https://jardinmajorelle.com"' in html
    assert 'href="https://www.openstreetmap.org/node/1"' in html
    assert "OpenStreetMap" in html
    assert "Site web" in html


def test_day_card_builds_visits_slots_and_notes():
    html = _day_card_html(
        {
            "day": 2,
            "places": [{"name": "Jardin Majorelle", "category": "attraction"}],
            "restaurant": {"name": "Le Jardin", "category": "restaurant"},
            "accommodation": {"name": "Riad Yasmine", "category": "hotel"},
            "activity": {"name": "Balade en calèche", "category": "activity"},
            "opening_notes": ["Fermé le lundi"],
        },
        2,
    )

    assert "Jour 2" in html
    assert "1 visite" in html
    assert "Jardin Majorelle" in html
    assert "Restauration" in html
    assert "Hébergement" in html
    assert "Activité" in html
    assert "Le Jardin" in html
    assert "Riad Yasmine" in html
    assert "Balade en calèche" in html
    assert "Horaires à vérifier : Fermé le lundi" in html


def test_day_card_handles_empty_day():
    html = _day_card_html({"day": 1, "places": []}, 1)

    assert "Jour 1" in html
    assert "0 visite" in html
    assert "Temps libre et découvertes personnelles." in html


def test_program_sources_deduplicates_by_url():
    program = {
        "items": [
            {
                "places": [
                    {
                        "name": "Jardin Majorelle",
                        "source_name": "OpenStreetMap",
                        "source_url": "https://www.openstreetmap.org/node/1",
                    }
                ],
                "restaurant": {
                    "name": "Le Jardin",
                    "source_name": "OpenStreetMap",
                    "source_url": "https://www.openstreetmap.org/node/1",
                },
                "activity": {
                    "name": "Balade",
                    "source_name": "Office de tourisme",
                    "source_url": "https://example.com/balade",
                },
            }
        ]
    }

    sources = program_sources(program)

    assert [source["url"] for source in sources] == [
        "https://www.openstreetmap.org/node/1",
        "https://example.com/balade",
    ]
    assert sources[0]["place"] == "Jardin Majorelle"
