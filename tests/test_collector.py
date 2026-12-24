"""Tests du collecteur de lieux touristiques (réseau simulé)."""

import pytest

from tools import collector
from tools.collector import collect_city_dataset, collect_city_places
from tools.models import GeoPoint, Place


@pytest.fixture(autouse=True)
def _reset_overpass_circuit_breaker():
    from tools import overpass

    overpass.reset_overpass_state()
    yield
    overpass.reset_overpass_state()


def test_collect_rejects_empty_city():
    with pytest.raises(ValueError):
        collect_city_places("   ")


def test_collect_returns_empty_when_city_not_found(monkeypatch):
    monkeypatch.setattr(collector, "geocode", lambda city: None)

    dataset = collect_city_dataset("Ville inconnue")

    assert dataset.city == "Ville inconnue"
    assert dataset.raw_places == []
    assert dataset.places == []


def test_collect_uses_overpass_categories_and_normalizes(monkeypatch):
    monkeypatch.setattr(
        collector,
        "geocode",
        lambda city: GeoPoint(latitude=31.63, longitude=-7.99),
    )
    calls = []

    def fake_search(lat, lon, category, radius_meters=None, limit=8):
        calls.append((category, limit))
        if category == "tourism":
            return [
                Place(
                    name="Jardin Majorelle",
                    category="attraction",
                    latitude=lat,
                    longitude=lon,
                )
            ]
        if category == "historic":
            return [
                Place(
                    name="Koutoubia",
                    category="monument",
                    latitude=lat,
                    longitude=lon,
                )
            ]
        return [
            Place(name="Jardin Majorelle", category="attraction", latitude=lat, longitude=lon),
            Place(name="Ménara", category="park", latitude=lat, longitude=lon),
        ]

    monkeypatch.setattr(collector, "search_places", fake_search)
    monkeypatch.setattr(
        collector,
        "search_pois_nominatim",
        lambda *args, **kwargs: pytest.fail("Le repli Nominatim ne doit pas être utilisé"),
    )

    dataset = collect_city_dataset("Marrakech", limit=9)

    assert [category for category, _ in calls] == [
        "tourism",
        "historic",
        "leisure",
        "natural",
    ]
    assert [place.name for place in dataset.places] == [
        "Jardin Majorelle",
        "Koutoubia",
        "Ménara",
    ]
    assert all(place.city == "Marrakech" for place in dataset.places)
    assert len(dataset.raw_places) == 6


def test_collect_falls_back_to_nominatim_when_overpass_is_empty(monkeypatch):
    monkeypatch.setattr(
        collector,
        "geocode",
        lambda city: GeoPoint(latitude=31.63, longitude=-7.99),
    )
    monkeypatch.setattr(collector, "search_places", lambda *args, **kwargs: [])
    captured = {}

    def fake_nominatim(
        lat,
        lon,
        keywords,
        radius_meters,
        limit,
        allowed_categories,
        excluded_types,
    ):
        captured["keywords"] = keywords
        captured["allowed_categories"] = allowed_categories
        captured["excluded_types"] = excluded_types
        return [
            Place(
                name="Musée de Marrakech",
                category="museum",
                latitude=lat,
                longitude=lon,
            )
        ]

    monkeypatch.setattr(collector, "search_pois_nominatim", fake_nominatim)

    dataset = collect_city_dataset("Marrakech", limit=5)

    assert [place.name for place in dataset.places] == ["Musée de Marrakech"]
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


def test_collect_filters_invalid_places_and_respects_limit(monkeypatch):
    monkeypatch.setattr(
        collector,
        "geocode",
        lambda city: GeoPoint(latitude=31.63, longitude=-7.99),
    )
    monkeypatch.setattr(
        collector,
        "search_places",
        lambda lat, lon, category, radius_meters=None, limit=8: [
            Place(name="A", category="attraction", latitude=lat, longitude=lon),
            Place(name="B", category="museum", latitude=lat, longitude=lon),
            Place(name="", category="museum", latitude=lat, longitude=lon),
        ],
    )
    monkeypatch.setattr(collector, "search_pois_nominatim", lambda *a, **k: [])

    dataset = collect_city_dataset("Marrakech", limit=2)

    assert [place.name for place in dataset.places] == ["A", "B"]
