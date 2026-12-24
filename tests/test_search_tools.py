"""Tests des quatre outils touristiques et de leurs métadonnées de source."""

from datetime import UTC, datetime

import pytest

from tools import geocoding, overpass, search_tools, tourism
from tools.langchain_tools import TOOL_BY_NAME, build_tool_node, run_tool
from tools.models import GeoPoint, Place, ToolResult
from tools.normalization import (
    build_osm_url,
    extract_availability,
    extract_price,
)

FIXED_TIME = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _reset_overpass_circuit_breaker():
    overpass.reset_overpass_state()
    yield
    overpass.reset_overpass_state()


def _point() -> GeoPoint:
    return GeoPoint(latitude=31.63, longitude=-7.99, display_name="Marrakech, Maroc")


def _place(name: str, category: str, **overrides) -> Place:
    data = {
        "name": name,
        "category": category,
        "latitude": 31.63,
        "longitude": -7.99,
        "city": "Marrakech",
        "source": "openstreetmap",
        "source_name": "OpenStreetMap (Overpass)",
        "source_url": "https://www.openstreetmap.org/node/123",
        "retrieved_at": FIXED_TIME,
    }
    data.update(overrides)
    return Place(**data)


def test_search_tourist_places_returns_common_json_and_sources(monkeypatch):
    monkeypatch.setattr(search_tools, "geocode", lambda destination: _point())
    categories = []

    def fake_search(lat, lon, category, radius_meters=None, limit=8):
        categories.append(category)
        if category == "tourism":
            return [_place("Jardin Majorelle", "attraction")]
        return [
            _place(
                "Koutoubia",
                "monument",
                latitude=31.62,
                longitude=-7.99,
                source_url="https://www.openstreetmap.org/way/456",
            )
        ]

    monkeypatch.setattr(tourism, "search_places", fake_search)

    result = search_tools.search_tourist_places(
        "Marrakech", limit=3, radius_meters=3000
    )

    assert isinstance(result, ToolResult)
    assert result.tool == "search_tourist_places"
    assert result.status == "ok"
    assert result.count == 2
    assert categories == ["tourism", "historic", "leisure"]
    assert [place.name for place in result.results] == [
        "Jardin Majorelle",
        "Koutoubia",
    ]
    assert result.results[0].source_name == "OpenStreetMap (Overpass)"
    assert result.results[0].source_url == "https://www.openstreetmap.org/node/123"
    assert result.results[0].retrieved_at == FIXED_TIME
    assert len(result.sources) == 2
    assert result.sources[0].url == "https://www.openstreetmap.org/node/123"

    payload = result.as_dict()
    assert payload["count"] == 2
    assert payload["results"][0]["name"] == "Jardin Majorelle"
    assert payload["retrieved_at"].startswith("2026-")


def test_search_restaurants_filters_by_cuisine_without_inventing(monkeypatch):
    monkeypatch.setattr(search_tools, "geocode", lambda destination: _point())
    monkeypatch.setattr(
        tourism,
        "search_places",
        lambda *args, **kwargs: [
            _place(
                "Chez Ali",
                "restaurant",
                cuisine="marocaine",
                price="120 MAD",
                opening_hours="12:00-23:00",
                availability=None,
            ),
            _place("Pizza Roma", "restaurant", cuisine="italienne"),
        ],
    )

    result = search_tools.search_restaurants("Marrakech", cuisine="marocaine")

    assert result.status == "ok"
    assert [place.name for place in result.results] == ["Chez Ali"]
    assert result.results[0].cuisine == "marocaine"
    assert result.results[0].price == "120 MAD"
    assert result.results[0].opening_hours == "12:00-23:00"
    assert result.results[0].availability is None

    missing = search_tools.search_restaurants("Marrakech", cuisine="japonaise")
    assert missing.status == "empty"
    assert missing.results == []
    assert missing.errors


def test_search_accommodations_uses_nominatim_fallback_and_keeps_unknowns(
    monkeypatch,
):
    monkeypatch.setattr(search_tools, "geocode", lambda destination: _point())
    monkeypatch.setattr(tourism, "search_places", lambda *args, **kwargs: [])
    captured = {}

    def fake_nominatim(
        lat,
        lon,
        keywords,
        radius_meters,
        limit,
        allowed_categories,
        allowed_types,
    ):
        captured["keywords"] = keywords
        captured["allowed_categories"] = allowed_categories
        captured["allowed_types"] = allowed_types
        return [
            _place(
                "Riad Yasmine",
                "hotel",
                source="openstreetmap-nominatim",
                source_name="OpenStreetMap (Nominatim)",
                source_url="https://www.openstreetmap.org/node/77",
                price=None,
                availability=None,
            )
        ]

    monkeypatch.setattr(tourism, "search_pois_nominatim", fake_nominatim)

    result = search_tools.search_accommodations("Marrakech", limit=4)

    assert result.status == "ok"
    assert [place.name for place in result.results] == ["Riad Yasmine"]
    assert result.results[0].category == "hotel"
    assert result.results[0].price is None
    assert result.results[0].availability is None
    assert "hotel" in captured["keywords"]
    assert "hotel" in captured["allowed_types"]
    assert captured["allowed_categories"] == {"tourism"}


def test_search_activities_combines_categories_and_prioritizes_interests(monkeypatch):
    monkeypatch.setattr(search_tools, "geocode", lambda destination: _point())
    categories = []

    def fake_search(lat, lon, category, radius_meters=None, limit=8):
        categories.append(category)
        if category == "activity":
            return [
                _place("Parc de loisirs", "park", description="Espace nature"),
                _place("Musée de la ville", "museum", description="Culture locale"),
            ]
        return [_place("Stade local", "sports_centre")]

    monkeypatch.setattr(tourism, "search_places", fake_search)

    result = search_tools.search_activities(
        "Marrakech",
        interests=["culture"],
        limit=5,
        radius_meters=3000,
    )

    assert result.status == "ok"
    assert categories == ["activity", "leisure_activity", "natural"]
    assert result.count == 3
    assert result.results[0].name == "Musée de la ville"
    assert {place.name for place in result.results} == {
        "Parc de loisirs",
        "Musée de la ville",
        "Stade local",
    }


def test_search_tools_handles_missing_destination_and_geocoding_errors(monkeypatch):
    blank = search_tools.search_tourist_places("   ")
    assert blank.status == "error"
    assert blank.results == []
    assert "obligatoire" in blank.errors[0]

    calls = []

    def fail_geocode(destination):
        calls.append(destination)

    monkeypatch.setattr(search_tools, "geocode", fail_geocode)

    for tool in (
        search_tools.search_tourist_places,
        search_tools.search_restaurants,
        search_tools.search_accommodations,
        search_tools.search_activities,
    ):
        result = tool("Ville inconnue")
        assert result.status == "error"
        assert result.results == []
        assert "introuvable" in result.errors[0]
    assert calls == ["Ville inconnue"] * 4


def test_search_tools_returns_empty_status_when_no_source_has_results(monkeypatch):
    monkeypatch.setattr(search_tools, "geocode", lambda destination: _point())
    monkeypatch.setattr(tourism, "search_places", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        tourism,
        "search_pois_nominatim",
        lambda *args, **kwargs: [],
    )

    result = search_tools.search_tourist_places("Marrakech")

    assert result.status == "empty"
    assert result.results == []
    assert result.sources == []
    assert result.errors


def test_overpass_parses_price_source_url_and_retrieval_date(monkeypatch):
    elements = [
        {
            "type": "node",
            "id": 321,
            "lat": 31.64,
            "lon": -8.0,
            "tags": {
                "name": "Musée test",
                "tourism": "museum",
                "charge": "50 MAD",
                "charge:currency": "MAD",
                "opening_hours": "9-18",
            },
        },
        {
            "type": "way",
            "id": 654,
            "center": {"lat": 31.65, "lon": -8.01},
            "tags": {
                "name": "Jardin gratuit",
                "tourism": "attraction",
                "fee": "no",
            },
        },
    ]
    monkeypatch.setattr(overpass, "query_overpass", lambda query: elements)

    places = overpass.search_places(31.63, -7.99, "tourism", limit=2)

    assert [place.name for place in places] == ["Musée test", "Jardin gratuit"]
    assert places[0].price == "50 MAD"
    assert places[0].price_currency == "MAD"
    assert places[0].source_name == "OpenStreetMap (Overpass)"
    assert places[0].source_url == "https://www.openstreetmap.org/node/321"
    assert places[0].retrieved_at is not None
    assert places[0].availability is None
    assert places[1].price == "Gratuit"
    assert places[1].source_url == "https://www.openstreetmap.org/way/654"


def test_price_and_source_helpers_never_invent_missing_values():
    assert extract_price({"fee": "yes"}) == (None, None)
    assert extract_price({"fee": "no"}) == ("Gratuit", None)
    assert extract_price({"charge": "12 EUR"}) == ("12 EUR", None)
    assert extract_price({"charge": "12", "charge:currency": "eur"}) == (
        "12",
        "EUR",
    )
    assert extract_availability({}) is None
    assert extract_availability({"availability": "open"}) == "open"
    assert build_osm_url("node", 12) == "https://www.openstreetmap.org/node/12"
    assert build_osm_url("invalid", 12) is None
    assert build_osm_url("node", None) is None


def test_langchain_tools_registry_and_common_payload(monkeypatch):
    assert list(TOOL_BY_NAME) == [
        "search_tourist_places",
        "search_restaurants",
        "search_accommodations",
        "search_activities",
    ]
    assert type(build_tool_node()).__name__ == "ToolNode"

    monkeypatch.setattr(search_tools, "geocode", lambda destination: _point())
    monkeypatch.setattr(
        tourism,
        "search_places",
        lambda *args, **kwargs: [
            _place("Jardin Majorelle", "attraction"),
            _place("Koutoubia", "monument"),
        ],
    )

    payload = run_tool("search_tourist_places", destination="Marrakech", limit=2)

    assert payload["tool"] == "search_tourist_places"
    assert payload["count"] == 2
    assert payload["results"][0]["source_url"].startswith(
        "https://www.openstreetmap.org/"
    )

    with pytest.raises(ValueError, match="inconnu"):
        run_tool("outil_inconnu")

    # Vérifie que les wrappers partagent bien le même modèle d'entrée.
    assert "destination" in TOOL_BY_NAME["search_restaurants"].args_schema.model_json_schema()["properties"]
    assert "cuisine" in TOOL_BY_NAME["search_restaurants"].args_schema.model_json_schema()["properties"]
    assert "interests" in TOOL_BY_NAME["search_activities"].args_schema.model_json_schema()["properties"]


def test_geocoding_fallback_sets_source_metadata(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return [
                {
                    "name": "Riad Test",
                    "category": "tourism",
                    "type": "hotel",
                    "lat": "31.635",
                    "lon": "-7.992",
                    "display_name": "Riad Test, Marrakech",
                    "osm_type": "node",
                    "osm_id": 99,
                    "extratags": {"charge": "300 MAD", "availability": "open"},
                }
            ]

    monkeypatch.setattr(geocoding.httpx, "get", lambda *args, **kwargs: FakeResponse())

    places = geocoding.search_pois_nominatim(
        31.63,
        -7.99,
        keywords=["hotel"],
        radius_meters=1000,
        limit=1,
        allowed_categories={"tourism"},
        allowed_types={"hotel"},
    )

    assert len(places) == 1
    place = places[0]
    assert place.source == "openstreetmap-nominatim"
    assert place.source_name == "OpenStreetMap (Nominatim)"
    assert place.source_url == "https://www.openstreetmap.org/node/99"
    assert place.price == "300 MAD"
    assert place.availability == "open"
    assert place.retrieved_at is not None


def test_search_tools_validate_radius_and_catch_unexpected_errors(monkeypatch):
    invalid = search_tools.search_tourist_places("Marrakech", radius_meters=10)
    assert invalid.status == "error"
    assert "rayon" in invalid.errors[0].lower()
    assert invalid.results == []

    monkeypatch.setattr(search_tools, "geocode", lambda destination: _point())

    def broken_search(*args, **kwargs):
        raise RuntimeError("panne réseau simulée")

    monkeypatch.setattr(tourism, "search_places", broken_search)

    failed = search_tools.search_restaurants("Marrakech", radius_meters=1500)
    assert failed.status == "error"
    assert failed.results == []
    assert "panne réseau simulée" in failed.errors[0]


def test_search_tools_adds_consultable_source_url_when_osm_id_missing(monkeypatch):
    monkeypatch.setattr(search_tools, "geocode", lambda destination: _point())
    monkeypatch.setattr(
        tourism,
        "search_places",
        lambda *args, **kwargs: [
            Place(
                name="Lieu sans identifiant OSM",
                category="attraction",
                latitude=31.63,
                longitude=-7.99,
                source="openstreetmap",
            )
        ],
    )

    result = search_tools.search_tourist_places("Marrakech")

    assert result.status == "ok"
    place = result.results[0]
    assert place.source_url is not None
    assert place.source_url.startswith("https://www.openstreetmap.org/search?query=")
    assert place.retrieved_at is not None
    assert result.sources[0].url == place.source_url


def test_restaurants_cuisine_filter_applies_before_limiting(monkeypatch):
    monkeypatch.setattr(search_tools, "geocode", lambda destination: _point())
    monkeypatch.setattr(
        tourism,
        "search_places",
        lambda *args, **kwargs: [
            _place("Pizza Roma", "restaurant", cuisine="italienne"),
            _place("Chez Ali", "restaurant", cuisine="marocaine"),
        ],
    )

    result = search_tools.search_restaurants(
        "Marrakech",
        cuisine="marocaine",
        limit=1,
    )

    assert result.status == "ok"
    assert [place.name for place in result.results] == ["Chez Ali"]
