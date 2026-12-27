"""Tests du constructeur de cartes Folium réutilisable."""

from frontend.components.map_view import (
    CATEGORY_STYLES,
    build_map,
    category_key,
    collect_map_places,
)

PLACES = [
    {
        "name": "Jardin Majorelle",
        "category": "garden",
        "latitude": 31.6415,
        "longitude": -8.0031,
        "city": "Marrakech",
    },
    {
        "name": "Palais Bahia",
        "category": "museum",
        "latitude": 31.6215,
        "longitude": -7.9834,
        "city": "Marrakech",
    },
    {
        "name": "Sans coordonnées",
        "category": "museum",
    },
]

PROGRAM = {
    "destination": "Marrakech",
    "days": 2,
    "currency": "MAD",
    "items": [
        {
            "day": 1,
            "places": [PLACES[0]],
            "restaurant": {
                "name": "Le Jardin",
                "category": "restaurant",
                "latitude": 31.635,
                "longitude": -8.005,
            },
            "accommodation": None,
            "activity": None,
        },
        {
            "day": 2,
            "places": [PLACES[1]],
            "restaurant": None,
            "accommodation": {
                "name": "Riad Bahia",
                "category": "hotel",
                "latitude": 31.622,
                "longitude": -7.985,
            },
            "activity": {
                "name": "Cours de cuisine",
                "category": "activity",
                "latitude": 31.63,
                "longitude": -7.99,
            },
        },
    ],
}


def test_category_key_maps_keywords_and_fallback():
    assert category_key({"category": "restaurant"}) == "restaurant"
    assert category_key({"category": "hotel"}) == "accommodation"
    assert category_key({"category": "garden"}) == "nature"
    assert category_key({"category": "museum"}) == "culture"
    assert category_key({"name": "Souk El Mellah"}) == "shopping"
    assert category_key({"category": "inconnu"}) == "other"


def test_collect_map_places_filters_and_deduplicates():
    collected = collect_map_places(PLACES, PROGRAM)
    names = [place["name"] for place in collected]
    assert names == [
        "Jardin Majorelle",
        "Palais Bahia",
        "Le Jardin",
        "Riad Bahia",
        "Cours de cuisine",
    ]
    assert "Sans coordonnées" not in names
    assert all("_map_category" in place for place in collected)
    day_1 = next(place for place in collected if place["name"] == "Le Jardin")
    assert day_1["_map_category"] == "restaurant"
    assert day_1["_map_day"] == 1
    # Le lieu déjà présent dans `places` n'est pas dupliqué depuis le programme.
    assert names.count("Jardin Majorelle") == 1


def test_build_map_returns_none_without_geolocated_places():
    assert build_map([], None) is None
    assert build_map([{"name": "Sans position"}], None) is None


def test_build_map_contains_markers_routes_legend_and_osm_tiles():
    fmap = build_map(PLACES, PROGRAM)
    assert fmap is not None
    html = fmap.get_root().render()

    assert "OpenStreetMap" in html
    assert "Légende" in html
    assert CATEGORY_STYLES["nature"][0] in html
    assert CATEGORY_STYLES["culture"][0] in html
    assert CATEGORY_STYLES["shopping"][0] not in html
    assert "Jardin Majorelle" in html
    assert "Palais Bahia" in html
    assert "Le Jardin" in html
    assert "Riad Bahia" in html
    assert "Cours de cuisine" in html
    assert "Itinéraire du jour 1" in html
    assert "Itinéraire du jour 2" in html
    assert "fitBounds" in html
    assert "fullscreen" in html.lower()
    assert "border-radius:13px" in html
    # Catégories sans lieu : le groupe n'est pas ajouté à la carte.
    layer_names = [
        getattr(layer, "layer_name", None)
        for layer in fmap._children.values()
    ]
    assert "Restaurants & cafés" in layer_names
    assert "Hébergements" in layer_names
    assert "Activités & loisirs" in layer_names
    assert "Shopping & marchés" not in layer_names


def test_build_map_zooms_to_single_place():
    fmap = build_map([PLACES[0]], None)

    assert fmap is not None
    assert fmap.options["zoom"] == 15


def test_build_map_accepts_explicit_center_without_places():
    fmap = build_map([], None, center=(31.63, -8.0), zoom=12)
    assert fmap is not None
    assert fmap.location == [31.63, -8.0]
