"""Fonctions de haut niveau pour récupérer les données touristiques.

Combine le géocodage Nominatim, la recherche Overpass et un repli automatique
sur la recherche POI Nominatim lorsque Overpass est indisponible.

Les fonctions `find_*` restent la couche de collecte réutilisable ; les outils
publics exposés à l'agent sont définis dans `tools.search_tools`.
"""

from loguru import logger

from backend.core.config import get_settings
from tools.geocoding import geocode, search_pois_nominatim
from tools.models import GeoPoint, Place
from tools.normalization import (
    EXCLUDED_TOURISM_TYPES,
    normalize_name_key,
    normalize_places,
)
from tools.overpass import search_places

# Alias conservé pour compatibilité avec le code/tests existants
_EXCLUDED_TOURISM_TYPES = EXCLUDED_TOURISM_TYPES

_ACCOMMODATION_TYPES = {
    "hotel",
    "hostel",
    "guest_house",
    "motel",
    "apartment",
    "camp_site",
    "caravan_site",
    "chalet",
    "alpine_hut",
}

_ACTIVITY_TYPES = {
    "attraction",
    "museum",
    "monument",
    "castle",
    "viewpoint",
    "artwork",
    "gallery",
    "zoo",
    "theme_park",
    "park",
    "garden",
    "nature_reserve",
    "beach_resort",
    "marina",
    "sports_centre",
    "water_park",
    "bowling_alley",
    "fitness_centre",
    "golf_course",
    "amusement_arcade",
    "escape_game",
}


def _search_by_categories(
    point: GeoPoint,
    categories: tuple[str, ...],
    radius_meters: int,
    limit: int,
) -> list[Place]:
    """Interroge Overpass pour plusieurs familles en respectant le quota."""
    places: list[Place] = []
    for category in categories:
        remaining = limit - len(places)
        if remaining <= 0:
            break
        places.extend(
            search_places(
                point.latitude,
                point.longitude,
                category=category,
                radius_meters=radius_meters,
                limit=remaining,
            )
        )
    return places


def _finalize_places(
    places: list[Place],
    destination: str,
    limit: int,
) -> list[Place]:
    """Normalise, déduplique et borne les résultats d'une recherche."""
    return normalize_places(places, city=destination)[:limit]


def find_tourism_places(
    destination: str,
    radius_meters: int | None = None,
    limit: int = 8,
    *,
    point: GeoPoint | None = None,
) -> list[Place]:
    """Recherche les principaux lieux touristiques d'une destination."""
    point = point or geocode(destination)
    if point is None:
        return []

    radius = radius_meters or get_settings().overpass_radius_meters
    places = _search_by_categories(
        point,
        ("tourism", "historic"),
        radius_meters=radius,
        limit=limit,
    )

    if not places:
        logger.info(
            "Overpass indisponible ou sans résultat pour '{}', repli sur Nominatim",
            destination,
        )
        places = search_pois_nominatim(
            point.latitude,
            point.longitude,
            keywords=["museum", "attraction", "monument"],
            radius_meters=radius,
            limit=limit,
            allowed_categories={"tourism", "historic"},
            excluded_types=_EXCLUDED_TOURISM_TYPES,
        )

    return _finalize_places(places, destination, limit)


def find_restaurants(
    destination: str,
    radius_meters: int | None = None,
    limit: int = 8,
    cuisine: str | None = None,
    *,
    point: GeoPoint | None = None,
) -> list[Place]:
    """Recherche des restaurants et cafés autour d'une destination.

    `cuisine` filtre les résultats sur la cuisine explicitement renseignée
    par OpenStreetMap. Aucun résultat n'est inventé si aucune correspondance
    n'est trouvée.
    """
    point = point or geocode(destination)
    if point is None:
        return []

    radius = radius_meters or get_settings().overpass_radius_meters
    # Prévoir une marge lorsque la cuisine est filtrée afin de ne pas
    # retourner une liste vide alors que des correspondances existent au-delà
    # des premiers résultats.
    query_limit = min(limit * 3, 60) if cuisine else limit
    places = _search_by_categories(
        point,
        ("restaurant",),
        radius_meters=radius,
        limit=query_limit,
    )

    if not places:
        logger.info(
            "Overpass indisponible ou sans résultat pour '{}', repli sur Nominatim",
            destination,
        )
        places = search_pois_nominatim(
            point.latitude,
            point.longitude,
            keywords=["restaurant", "cafe"],
            radius_meters=radius,
            limit=query_limit,
            allowed_categories={"amenity"},
        )

    finalized = _finalize_places(places, destination, query_limit)
    if cuisine:
        cuisine_key = normalize_name_key(cuisine)
        if cuisine_key:
            finalized = [
                place
                for place in finalized
                if place.cuisine
                and cuisine_key in normalize_name_key(place.cuisine)
            ]
    return finalized[:limit]


def find_accommodations(
    destination: str,
    radius_meters: int | None = None,
    limit: int = 8,
    *,
    point: GeoPoint | None = None,
) -> list[Place]:
    """Recherche des hôtels, auberges et autres hébergements touristiques."""
    point = point or geocode(destination)
    if point is None:
        return []

    radius = radius_meters or get_settings().overpass_radius_meters
    places = _search_by_categories(
        point,
        ("accommodation",),
        radius_meters=radius,
        limit=limit,
    )

    if not places:
        logger.info(
            "Overpass indisponible ou sans résultat pour '{}', repli sur Nominatim",
            destination,
        )
        places = search_pois_nominatim(
            point.latitude,
            point.longitude,
            keywords=["hotel", "hostel", "guest house"],
            radius_meters=radius,
            limit=limit,
            allowed_categories={"tourism"},
            allowed_types=_ACCOMMODATION_TYPES,
        )

    return _finalize_places(places, destination, limit)


def find_activities(
    destination: str,
    radius_meters: int | None = None,
    limit: int = 8,
    interests: list[str] | None = None,
    *,
    point: GeoPoint | None = None,
) -> list[Place]:
    """Recherche des activités culturelles, sportives et de loisirs.

    Les centres d'intérêt servent uniquement à prioriser les résultats dont
    les informations OSM correspondent ; ils ne créent aucune donnée.
    """
    point = point or geocode(destination)
    if point is None:
        return []

    radius = radius_meters or get_settings().overpass_radius_meters
    places = _search_by_categories(
        point,
        ("activity", "leisure_activity"),
        radius_meters=radius,
        limit=limit,
    )

    if not places:
        logger.info(
            "Overpass indisponible ou sans résultat pour '{}', repli sur Nominatim",
            destination,
        )
        places = search_pois_nominatim(
            point.latitude,
            point.longitude,
            keywords=["museum", "attraction", "park", "sports centre"],
            radius_meters=radius,
            limit=limit,
            allowed_categories={"tourism", "leisure", "historic"},
            allowed_types=_ACTIVITY_TYPES,
        )

    finalized = _finalize_places(places, destination, limit)
    interest_keys = [
        key for key in (normalize_name_key(item) for item in (interests or [])) if key
    ]
    if interest_keys:
        def _interest_score(place: Place) -> int:
            haystack = normalize_name_key(
                " ".join(
                    value
                    for value in (
                        place.name,
                        place.category,
                        place.description or "",
                        place.cuisine or "",
                    )
                    if value
                )
            )
            return sum(1 for key in interest_keys if key in haystack)

        finalized = sorted(finalized, key=_interest_score, reverse=True)
    return finalized[:limit]


def places_to_dicts(places: list[Place]) -> list[dict]:
    """Sérialise les lieux pour l'état LangGraph et l'API (JSON compatible)."""
    return [place.model_dump(mode="json") for place in places]
