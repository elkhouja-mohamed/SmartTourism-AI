"""Tests de normalisation, validation et déduplication des lieux."""

from tools.models import Place
from tools.normalization import (
    clean_text,
    coordinates_are_valid,
    deduplicate_places,
    normalize_name_key,
    normalize_place,
    normalize_places,
    place_dedupe_key,
)


def _place(**overrides) -> Place:
    data = {
        "name": "Jardin Majorelle",
        "category": "attraction",
        "latitude": 31.6417,
        "longitude": -8.0031,
    }
    data.update(overrides)
    return Place(**data)


def test_clean_text_removes_whitespace_and_placeholders():
    assert clean_text("  Musée   de Marrakech ") == "Musée de Marrakech"
    assert clean_text("") is None
    assert clean_text("   ") is None
    assert clean_text("N/A") is None
    assert clean_text("inconnu") is None
    assert clean_text(None) is None


def test_normalize_name_key_ignores_case_accents_and_punctuation():
    assert normalize_name_key("Jardin Majorelle !") == "jardin majorelle"
    assert normalize_name_key("MUSÉE  d'Art") == "musee d art"
    assert normalize_name_key(None) == ""


def test_coordinates_are_valid():
    assert coordinates_are_valid(31.6, -8.0) is True
    assert coordinates_are_valid(-90, 180) is True
    assert coordinates_are_valid(91, 0) is False
    assert coordinates_are_valid(0, 181) is False
    assert coordinates_are_valid(None, 0) is False


def test_normalize_place_rejects_missing_name_or_coordinates():
    assert normalize_place(_place(name="   ")) is None
    assert normalize_place(_place(latitude=100)) is None
    assert normalize_place(_place(longitude=181)) is None


def test_normalize_place_cleans_fields_and_fills_city():
    place = _place(
        name="  Jardin Majorelle ",
        category="",
        description="  Jardin botanique ",
        city=None,
        address="  ",
        website=" https://example.org ",
        osm_type="NODE",
        osm_id="123",
    )

    normalized = normalize_place(place, city=" Marrakech ")

    assert normalized is not None
    assert normalized.name == "Jardin Majorelle"
    assert normalized.category == "place"
    assert normalized.description == "Jardin botanique"
    assert normalized.city == "Marrakech"
    assert normalized.address is None
    assert normalized.website == "https://example.org"
    assert normalized.osm_type == "node"
    assert normalized.osm_id == 123


def test_normalize_place_does_not_invent_missing_information():
    normalized = normalize_place(_place())

    assert normalized is not None
    assert normalized.description is None
    assert normalized.city is None
    assert normalized.address is None
    assert normalized.opening_hours is None
    assert normalized.website is None


def test_deduplicate_by_osm_identity_merges_missing_fields():
    primary = _place(
        name="Jardin Majorelle",
        osm_type="node",
        osm_id=1,
        website=None,
        description=None,
    )
    duplicate = _place(
        name="Jardin Majorelle",
        osm_type="node",
        osm_id=1,
        website="https://example.org",
        description="Jardin botanique",
    )

    result = deduplicate_places([primary, duplicate])

    assert len(result) == 1
    assert result[0].website == "https://example.org"
    assert result[0].description == "Jardin botanique"


def test_deduplicate_by_name_city_and_close_position():
    first = _place(name="Koutoubia", city="Marrakech", latitude=31.6238, longitude=-7.9933)
    second = _place(
        name="KOUTOUBIA",
        city="Marrakech",
        latitude=31.62381,
        longitude=-7.99329,
        opening_hours="8-18",
    )
    distant = _place(name="Koutoubia", city="Rabat", latitude=34.02, longitude=-6.84)

    result = deduplicate_places([first, second, distant])

    assert len(result) == 2
    assert result[0].opening_hours == "8-18"
    assert result[1].city == "Rabat"


def test_normalize_places_skips_invalid_and_deduplicates():
    valid = _place(name="A", osm_type="node", osm_id=1)
    invalid = _place(name="", latitude=0, longitude=0)
    duplicate = _place(name="A", osm_type="node", osm_id=1, city="Marrakech")

    result = normalize_places([valid, invalid, duplicate], city="Marrakech")

    assert len(result) == 1
    assert result[0].city == "Marrakech"


def test_place_dedupe_key_prefers_osm_identity():
    assert place_dedupe_key(_place(osm_type="node", osm_id=42)) == "osm:node:42"

    key = place_dedupe_key(_place(name="Jardin Majorelle", city="Marrakech"))
    assert key.startswith("name:jardin majorelle|marrakech|")
