"""Tests des clients de données touristiques (réseau simulé)."""

import httpx
import pytest

from tools import geocoding, overpass, tourism
from tools.models import GeoPoint, Place


@pytest.fixture(autouse=True)
def _reset_overpass_circuit_breaker():
    overpass.reset_overpass_state()
    yield
    overpass.reset_overpass_state()


class FakeResponse:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error

    def raise_for_status(self):
        if self.error:
            raise self.error

    def json(self):
        return self.payload


def test_build_around_query_contains_category_and_radius():
    query = overpass.build_around_query("tourism", 48.85, 2.35, 1500, limit=5)
    assert "[out:json]" in query
    assert 'nwr["tourism"~' in query
    assert "(around:1500,48.85,2.35)" in query
    assert "out center 5;" in query


def test_build_around_query_rejects_unknown_category():
    try:
        overpass.build_around_query("unknown", 0, 0, 100)
    except ValueError:
        pass
    else:
        raise AssertionError("ValueError attendue")


def test_query_overpass_falls_back_to_next_endpoint(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise httpx.ConnectTimeout("timeout")
        return FakeResponse({"elements": [{"id": 1}]})

    monkeypatch.setattr(overpass.httpx, "post", fake_post)

    elements = overpass.query_overpass("query")

    assert elements == [{"id": 1}]
    assert len(calls) == 2


def test_query_overpass_returns_empty_when_all_endpoints_fail(monkeypatch):
    def fake_post(url, **kwargs):
        raise httpx.HTTPError("down")

    monkeypatch.setattr(overpass.httpx, "post", fake_post)

    assert overpass.query_overpass("query") == []


def test_query_overpass_disabled_skips_network(monkeypatch):
    from backend.core.config import Settings

    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        raise AssertionError("Aucun appel réseau attendu")

    monkeypatch.setattr(overpass, "get_settings", lambda: Settings(overpass_enabled=False))
    monkeypatch.setattr(overpass.httpx, "post", fake_post)

    assert overpass.query_overpass("query") == []
    assert calls == []


def test_query_overpass_skips_requests_during_cooldown(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        raise httpx.HTTPError("down")

    monkeypatch.setattr(overpass.httpx, "post", fake_post)

    assert overpass.query_overpass("query") == []
    assert len(calls) == 2
    # Deuxième appel immédiat : le circuit breaker évite tout nouvel appel réseau
    assert overpass.query_overpass("query") == []
    assert len(calls) == 2


def test_search_places_parses_and_deduplicates(monkeypatch):
    elements = [
        {
            "type": "node",
            "lat": 31.64,
            "lon": -8.0,
            "tags": {
                "name": "Jardin Majorelle",
                "tourism": "attraction",
                "addr:street": "Rue Yves Saint Laurent",
                "website": "https://example.org",
            },
        },
        {
            "type": "way",
            "center": {"lat": 31.65, "lon": -8.01},
            "tags": {"name": "Musée", "tourism": "museum", "opening_hours": "9-18"},
        },
        {"type": "node", "lat": 31.66, "lon": -8.02, "tags": {"name": "Musée"}},
        {"type": "node", "lat": 31.67, "lon": -8.03, "tags": {"tourism": "viewpoint"}},
    ]
    monkeypatch.setattr(overpass, "query_overpass", lambda query: elements)

    places = overpass.search_places(31.64, -8.0, "tourism", limit=5)

    assert [place.name for place in places] == ["Jardin Majorelle", "Musée"]
    assert places[0].category == "attraction"
    assert places[0].address == "Rue Yves Saint Laurent"
    assert places[1].category == "museum"
    assert places[1].opening_hours == "9-18"


def test_geocode_success(monkeypatch):
    response = FakeResponse(
        [{"lat": "31.6258", "lon": "-7.9892", "display_name": "Marrakech, Maroc"}]
    )
    monkeypatch.setattr(geocoding.httpx, "get", lambda *a, **k: response)

    point = geocoding.geocode("Marrakech")

    assert isinstance(point, GeoPoint)
    assert point.latitude == 31.6258
    assert point.longitude == -7.9892


def test_geocode_handles_errors_and_empty_results(monkeypatch):
    def fake_get_error(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(geocoding.httpx, "get", fake_get_error)
    assert geocoding.geocode("Marrakech") is None

    monkeypatch.setattr(
        geocoding.httpx, "get", lambda *a, **k: FakeResponse([])
    )
    assert geocoding.geocode("Inconnu") is None


def test_find_tourism_places_combines_tourism_and_historic(monkeypatch):
    monkeypatch.setattr(
        tourism, "geocode", lambda destination: GeoPoint(latitude=1.0, longitude=2.0)
    )
    categories = []

    def fake_search(lat, lon, category, radius_meters=None, limit=8):
        categories.append(category)
        if category == "tourism":
            return [Place(name="A", category="attraction", latitude=1, longitude=2)]
        return [
            Place(name="A", category="attraction", latitude=1, longitude=2),
            Place(name="B", category="monument", latitude=1, longitude=2),
        ]

    monkeypatch.setattr(tourism, "search_places", fake_search)

    places = tourism.find_tourism_places("Ville", radius_meters=3000, limit=5)

    assert [place.name for place in places] == ["A", "B"]
    assert categories == ["tourism", "historic", "leisure"]


def test_find_restaurants_returns_empty_without_geocode(monkeypatch):
    monkeypatch.setattr(tourism, "geocode", lambda destination: None)
    assert tourism.find_restaurants("Inconnu") == []


def test_search_pois_nominatim_parses_and_filters(monkeypatch):
    calls = []

    def fake_get(url, params=None, **kwargs):
        calls.append(params["q"])
        if params["q"] == "museum":
            return FakeResponse(
                [
                    {
                        "name": "Musée A",
                        "category": "tourism",
                        "type": "museum",
                        "lat": "31.64",
                        "lon": "-8.00",
                        "display_name": "Musée A, Marrakech, Maroc",
                        "extratags": {
                            "website": "https://musee.example",
                            "opening_hours": "9-18",
                        },
                    },
                    {
                        "name": "Hôtel X",
                        "category": "tourism",
                        "type": "hotel",
                        "lat": "31.65",
                        "lon": "-8.01",
                        "display_name": "Hôtel X, Marrakech",
                    },
                ]
            )
        return FakeResponse(
            [
                {
                    "name": "Musée A",
                    "category": "tourism",
                    "type": "museum",
                    "lat": "31.64",
                    "lon": "-8.00",
                    "display_name": "Musée A, Marrakech, Maroc",
                },
                {
                    "name": "Monument B",
                    "category": "historic",
                    "type": "monument",
                    "lat": "31.648",
                    "lon": "-8.008",
                    "display_name": "Monument B, Marrakech",
                },
                {
                    "name": "Restaurant C",
                    "category": "amenity",
                    "type": "restaurant",
                    "lat": "31.67",
                    "lon": "-8.03",
                    "display_name": "Restaurant C, Marrakech",
                },
            ]
        )

    monkeypatch.setattr(geocoding.httpx, "get", fake_get)
    monkeypatch.setattr(geocoding.time, "sleep", lambda seconds: None)

    places = geocoding.search_pois_nominatim(
        31.63,
        -7.99,
        keywords=["museum", "attraction"],
        radius_meters=3000,
        limit=5,
        allowed_categories={"tourism", "historic"},
        excluded_types={"hotel"},
    )

    assert calls == ["museum", "attraction"]
    assert [place.name for place in places] == ["Musée A", "Monument B"]
    assert places[0].source == "openstreetmap-nominatim"
    assert places[0].website == "https://musee.example"
    assert places[0].opening_hours == "9-18"
    assert places[1].category == "monument"
    assert places[1].address == "Monument B, Marrakech"


def test_search_pois_nominatim_skips_unnamed_results(monkeypatch):
    def fake_get(url, params=None, **kwargs):
        return FakeResponse(
            [
                {
                    "name": "",
                    "category": "leisure",
                    "type": "park",
                    "lat": "31.99",
                    "lon": "-5.99",
                    "display_name": "Boumalne Dadès, Maroc",
                },
                {
                    "name": "Kasbah",
                    "category": "historic",
                    "type": "castle",
                    "lat": "31.98",
                    "lon": "-5.98",
                    "display_name": "Kasbah, Boumalne Dadès, Maroc",
                },
            ]
        )

    monkeypatch.setattr(geocoding.httpx, "get", fake_get)

    places = geocoding.search_pois_nominatim(
        31.99,
        -5.99,
        keywords=["park"],
        radius_meters=3000,
        limit=5,
        allowed_categories={"leisure", "historic"},
    )

    assert [place.name for place in places] == ["Kasbah"]


def test_find_tourism_places_falls_back_to_nominatim(monkeypatch):
    monkeypatch.setattr(
        tourism, "geocode", lambda destination: GeoPoint(latitude=31.63, longitude=-7.99)
    )
    monkeypatch.setattr(tourism, "search_places", lambda *args, **kwargs: [])
    captured = {}

    def fake_nominatim(
        lat, lon, keywords, radius_meters, limit, allowed_categories, excluded_types
    ):
        captured["keywords"] = keywords
        captured["allowed_categories"] = allowed_categories
        captured["excluded_types"] = excluded_types
        return [Place(name="Jardin Majorelle", category="attraction", latitude=lat, longitude=lon)]

    monkeypatch.setattr(tourism, "search_pois_nominatim", fake_nominatim)

    places = tourism.find_tourism_places("Marrakech", limit=4)

    assert [place.name for place in places] == ["Jardin Majorelle"]
    assert "museum" in captured["keywords"]
    assert captured["allowed_categories"] == {
        "tourism",
        "historic",
        "leisure",
        "natural",
        "waterway",
        "highway",
    }
    assert "hotel" in captured["excluded_types"]


def test_find_restaurants_falls_back_to_nominatim(monkeypatch):
    monkeypatch.setattr(
        tourism, "geocode", lambda destination: GeoPoint(latitude=31.63, longitude=-7.99)
    )
    monkeypatch.setattr(tourism, "search_places", lambda *args, **kwargs: [])
    captured = {}

    def fake_nominatim(lat, lon, keywords, radius_meters, limit, allowed_categories):
        captured["keywords"] = keywords
        captured["allowed_categories"] = allowed_categories
        return [Place(name="Chez Ali", category="restaurant", latitude=lat, longitude=lon)]

    monkeypatch.setattr(tourism, "search_pois_nominatim", fake_nominatim)

    places = tourism.find_restaurants("Marrakech", limit=4)

    assert [place.name for place in places] == ["Chez Ali"]
    assert "restaurant" in captured["keywords"]
    assert captured["allowed_categories"] == {"amenity"}
