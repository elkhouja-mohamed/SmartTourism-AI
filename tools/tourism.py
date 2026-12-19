"""Fonctions de haut niveau pour récupérer les premières données touristiques.

Combine le géocodage Nominatim, la recherche Overpass et un repli automatique
sur la recherche POI Nominatim lorsque Overpass est indisponible.
"""

from loguru import logger

from backend.core.config import get_settings
from tools.geocoding import geocode, search_pois_nominatim
from tools.models import Place
from tools.normalization import EXCLUDED_TOURISM_TYPES
from tools.overpass import search_places

# Alias conservé pour compatibilité avec le code/tests existants
_EXCLUDED_TOURISM_TYPES = EXCLUDED_TOURISM_TYPES


def find_tourism_places(
    destination: str,
    radius_meters: int | None = None,
    limit: int = 8,
) -> list[Place]:
    """Recherche les principaux lieux touristiques d'une destination."""
    point = geocode(destination)
    if point is None:
        return []

    radius = radius_meters or get_settings().overpass_radius_meters
    places = search_places(
        point.latitude,
        point.longitude,
        category="tourism",
        radius_meters=radius,
        limit=limit,
    )
    if len(places) < limit:
        historic = search_places(
            point.latitude,
            point.longitude,
            category="historic",
            radius_meters=radius,
            limit=limit - len(places),
        )
        existing_names = {place.name for place in places}
        places.extend(place for place in historic if place.name not in existing_names)

    if not places:
        logger.info(
            "Overpass indisponible ou sans résultat pour '{}', repli sur Nominatim",
            destination,
        )
        places = search_pois_nominatim(
            point.latitude,
            point.longitude,
            keywords=["museum", "attraction"],
            radius_meters=radius,
            limit=limit,
            allowed_categories={"tourism", "historic"},
            excluded_types=_EXCLUDED_TOURISM_TYPES,
        )

    return [
        place.model_copy(update={"city": place.city or destination})
        for place in places[:limit]
    ]


def find_restaurants(
    destination: str,
    radius_meters: int | None = None,
    limit: int = 8,
) -> list[Place]:
    """Recherche des restaurants et cafés autour d'une destination."""
    point = geocode(destination)
    if point is None:
        return []

    radius = radius_meters or get_settings().overpass_radius_meters
    places = search_places(
        point.latitude,
        point.longitude,
        category="restaurant",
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
            keywords=["restaurant", "cafe"],
            radius_meters=radius,
            limit=limit,
            allowed_categories={"amenity"},
        )

    return [
        place.model_copy(update={"city": place.city or destination})
        for place in places[:limit]
    ]


def places_to_dicts(places: list[Place]) -> list[dict]:
    """Sérialise les lieux pour l'état LangGraph et l'API."""
    return [place.model_dump() for place in places]
