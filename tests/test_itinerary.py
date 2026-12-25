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
    assert "120 MAD" in html
    assert "itinerary-price-estimated" in html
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
    assert "Prix non communiqué par la source" in html


def test_place_card_distinguishes_official_and_declared_prices():
    confirmed = _place_card_html(
        {
            "name": "Musée",
            "price": "70 MAD",
            "price_currency": "MAD",
            "price_reliability": "official_website",
        }
    )
    declared = _place_card_html(
        {
            "name": "Restaurant",
            "price": "90 MAD",
            "price_currency": "MAD",
            "price_reliability": "declared",
        }
    )

    assert "Tarif confirmé par une source officielle" in confirmed
    assert "Prix estimé depuis une source, à confirmer" in declared


def test_place_card_renders_tariff_retrieval_time_icon():
    html = _place_card_html(
        {
            "name": "Musée",
            "price": "70 MAD",
            "price_currency": "MAD",
            "price_retrieved_at": "2026-12-24T10:00:00+00:00",
        }
    )

    assert "Tarif récupéré le : 2026-12-24T10:00:00+00:00" in html
    assert 'class="lucide lucide-clock"' in html


def test_place_card_uses_distinct_confirmed_estimated_and_unavailable_badges():
    confirmed = _place_card_html({
        "name": "Musée",
        "price": "70 MAD",
        "price_currency": "MAD",
        "price_reliability": "official_website",
    })
    estimated = _place_card_html({
        "name": "Restaurant",
        "price": "120 MAD",
        "price_currency": "MAD",
        "price_reliability": "estimated",
    })
    unavailable = _place_card_html({"name": "Hôtel", "price": None})

    assert "itinerary-price-confirmed" in confirmed
    assert "Confirmé" in confirmed
    assert "itinerary-price-estimated" in estimated
    assert "Estimé" in estimated
    assert "itinerary-price-unavailable" in unavailable
    assert "Non communiqué par la source" in unavailable


def test_day_card_places_travel_distance_duration_and_cost_in_dedicated_section():
    html = _day_card_html({
        "day": 1,
        "places": [],
        "travel_legs": [{
            "from_name": "Hôtel",
            "to_name": "Musée",
            "distance_km": 1.2,
            "duration_minutes": 18,
            "is_estimate": False,
        }],
        "transport_items": [{
            "name": "Tramway",
            "price": "8 MAD",
            "price_currency": "MAD",
            "price_reliability": "official",
        }],
    }, 1)

    assert "itinerary-travel" in html
    assert "itinerary-travel-stats" in html
    assert "1,2 km" in html
    assert "18 min" in html
    assert "Tramway" in html
    assert "itinerary-price-confirmed" in html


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


def test_day_card_renders_travel_legs_and_provenance_links():
    html = _day_card_html(
        {
            "day": 1,
            "places": [
                {
                    "name": "Jardin Majorelle",
                    "category": "attraction",
                    "price": "100 MAD",
                    "price_currency": "MAD",
                    "price_source_name": "Office du Tourisme",
                    "price_source_url": "https://tourisme.gov.ma/jardin",
                    "source_url": "https://www.openstreetmap.org/node/1",
                    "source_name": "OpenStreetMap",
                }
            ],
            "travel_legs": [
                {
                    "from_name": "Jardin Majorelle",
                    "to_name": "Le Jardin",
                    "mode": "foot",
                    "distance_km": 1.2,
                    "duration_minutes": 15.0,
                    "is_estimate": False,
                    "source_name": "OSRM (OpenStreetMap, foot)",
                    "source_url": (
                        "https://www.openstreetmap.org/directions"
                        "?engine=fossgis_osrm_foot&route="
                        "31.630000,-8.000000;31.650000,-8.020000"
                    ),
                },
                {
                    "from_name": "Le Jardin",
                    "to_name": "Riad Yasmine",
                    "mode": "foot",
                    "distance_km": 2.5,
                    "duration_minutes": 65.0,
                    "is_estimate": True,
                    "source_url": None,
                },
            ],
        },
        1,
    )

    assert "itinerary-travel" in html
    assert "Déplacements" in html
    assert "Jardin Majorelle" in html and "Le Jardin" in html
    assert "1,2 km" in html and "15 min" in html
    assert "2,5 km" in html and "1 h 05" in html
    assert "itinerary-travel-kind-calculated" in html
    assert "itinerary-travel-kind-estimated" in html
    assert 'href="https://www.openstreetmap.org/directions?engine=fossgis_osrm_foot&amp;route=31.630000,-8.000000;31.650000,-8.020000"' in html
    assert "routing.openstreetmap.de" not in html
    assert 'href="https://tourisme.gov.ma/jardin"' in html
    assert "Office du Tourisme" in html


def test_day_card_converts_legacy_osrm_api_link_to_osm_directions():
    legacy = (
        "https://routing.openstreetmap.de/routed-foot/route/v1/foot/"
        "-8.003000,31.641000;-7.987000,31.632000"
        "?overview=false&steps=false&alternatives=false"
    )
    html = _day_card_html(
        {
            "day": 1,
            "places": [],
            "travel_legs": [
                {
                    "from_name": "Jardin Majorelle",
                    "to_name": "Médersa Ben Youssef",
                    "mode": "foot",
                    "distance_km": 1.2,
                    "duration_minutes": 15.0,
                    "is_estimate": False,
                    "source_name": "OSRM (OpenStreetMap, foot)",
                    "source_url": legacy,
                }
            ],
        },
        1,
    )

    assert (
        'href="https://www.openstreetmap.org/directions?engine=fossgis_osrm_foot'
        '&amp;route=31.641000,-8.003000;31.632000,-7.987000"'
    ) in html
    assert "routing.openstreetmap.de" not in html
    assert "/route/v1/" not in html


def test_day_card_renders_transport_cost_and_unavailable_status():
    html = _day_card_html(
        {
            "day": 1,
            "transport_items": [
                {
                    "name": "Bus vers le musée",
                    "category": "transport",
                    "price": "12 MAD",
                    "price_currency": "MAD",
                    "price_reliability": "official",
                },
                {
                    "name": "Taxi retour",
                    "category": "transport",
                    "price": None,
                    "price_reliability": "unverified",
                },
            ],
        },
        1,
    )

    assert "Bus vers le musée" in html
    assert "12 MAD" in html
    assert "itinerary-price-confirmed" in html
    assert "Taxi retour" in html
    assert "itinerary-price-unavailable" in html
    assert "Non communiqué" in html


def test_program_sources_include_price_transport_and_routing_sources():
    program = {
        "items": [
            {
                "day": 1,
                "places": [
                    {
                        "name": "Musée",
                        "price_source_name": "Ministère du Tourisme",
                        "price_source_url": "https://tourisme.gov.ma/tarifs",
                        "source_url": "https://www.openstreetmap.org/node/1",
                        "source_name": "OpenStreetMap",
                    }
                ],
                "transport_items": [
                    {
                        "name": "Transport jour 1",
                        "price_source_name": "Taxi officiel",
                        "price_source_url": "https://transport.gov.ma/taxi",
                        "source_url": "https://routing.openstreetmap.de/route",
                        "source_name": "OSRM",
                    }
                ],
            }
        ],
        "travel_summary": {
            "sources": [
                {
                    "name": "OSRM (OpenStreetMap, foot)",
                    "url": "https://routing.openstreetmap.de/route",
                }
            ]
        },
    }

    sources = program_sources(program)
    urls = [source["url"] for source in sources]
    assert urls == [
        "https://tourisme.gov.ma/tarifs",
        "https://www.openstreetmap.org/node/1",
        "https://transport.gov.ma/taxi",
        "https://routing.openstreetmap.de/route",
    ]
    assert any(source["place"] == "Transport jour 1" for source in sources)

    travel_only = program_sources(
        {
            "items": [],
            "travel_summary": {
                "sources": [
                    {
                        "name": "OSRM (OpenStreetMap, foot)",
                        "url": "https://routing.openstreetmap.de/route",
                    }
                ]
            },
        }
    )
    assert travel_only == [
        {
            "name": "OSRM (OpenStreetMap, foot)",
            "url": "https://routing.openstreetmap.de/route",
            "place": "Itinéraire",
        }
    ]
