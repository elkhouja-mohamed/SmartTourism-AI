"""Fonctions de haut niveau pour récupérer les données touristiques.

Combine le géocodage Nominatim, la recherche Overpass et un repli automatique
sur la recherche POI Nominatim lorsque Overpass est indisponible.

Les fonctions `find_*` restent la couche de collecte réutilisable ; les outils
publics exposés à l'agent sont définis dans `tools.search_tools`.
"""

from __future__ import annotations

from loguru import logger

from backend.core.config import get_settings
from tools.geocoding import geocode, search_pois_nominatim
from tools.models import GeoPoint, Place
from tools.normalization import (
    EXCLUDED_TOURISM_TYPES,
    align_place_with_destination,
    filter_places_for_destination,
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
    "natural",
}

_TOURISM_CATEGORIES = ("tourism", "historic", "leisure", "natural")
_ACTIVITY_CATEGORIES = ("activity", "leisure_activity", "natural")

# Mots-clés Nominatim : le quota est réparti entre eux pour éviter de ne
# retourner que des musées lorsque le premier mot-clé est très fourni.
_TOURISM_KEYWORDS = (
    "museum",
    "attraction",
    "monument",
    "garden",
    "park",
    "viewpoint",
)
_TOURISM_EXPANDED_KEYWORDS = (
    "attraction",
    "museum",
    "monument",
    "viewpoint",
    "garden",
    "park",
    "gorges",
    "kasbah",
    "ruins",
    "souk",
    "natural",
    "valley",
)
_TOURISM_ALLOWED_CATEGORIES = {
    "tourism",
    "historic",
    "leisure",
    "natural",
    "waterway",
    "highway",
}
_ACTIVITY_KEYWORDS = (
    "museum",
    "attraction",
    "park",
    "garden",
    "viewpoint",
    "sports centre",
    "kasbah",
)
_RESTAURANT_KEYWORDS = ("restaurant", "cafe")
_ACCOMMODATION_KEYWORDS = ("hotel", "hostel", "guest house", "riad")


def _search_by_categories(
    point: GeoPoint,
    categories: tuple[str, ...],
    radius_meters: int,
    limit: int,
) -> list[Place]:
    """Interroge Overpass pour plusieurs familles en répartissant le quota."""
    places: list[Place] = []
    total = len(categories)
    if total == 0 or limit <= 0:
        return places
    per_category = max(1, limit // total)
    for index, category in enumerate(categories):
        remaining = limit - len(places)
        if remaining <= 0:
            break
        if index == total - 1:
            quota = remaining
        else:
            quota = min(remaining, max(per_category, 2))
        places.extend(
            search_places(
                point.latitude,
                point.longitude,
                category=category,
                radius_meters=radius_meters,
                limit=quota,
            )
        )
    return places


def _finalize_places(
    places: list[Place],
    destination: str,
    limit: int,
    *,
    point: GeoPoint | None = None,
    radius_meters: int | None = None,
    base_radius_meters: int | None = None,
) -> list[Place]:
    """Normalise, déduplique, filtre par zone et borne les résultats."""
    normalized = normalize_places(places, city=destination)
    if point is not None and radius_meters is not None:
        normalized = filter_places_for_destination(
            normalized,
            destination,
            latitude=point.latitude,
            longitude=point.longitude,
            radius_meters=radius_meters,
            base_radius_meters=base_radius_meters,
        )
    normalized = [
        align_place_with_destination(place, destination) for place in normalized
    ]
    return normalized[:limit]


def _fallback_nominatim(
    point: GeoPoint,
    keywords: tuple[str, ...],
    *,
    radius: int,
    limit: int,
    allowed_categories: set[str] | None = None,
    excluded_types: set[str] | None = None,
    allowed_types: set[str] | None = None,
) -> list[Place]:
    """Recherche POI Nominatim en absorbant les erreurs réseau."""
    kwargs: dict[str, object] = {
        "radius_meters": radius,
        "limit": limit,
        "allowed_categories": allowed_categories,
    }
    if excluded_types:
        kwargs["excluded_types"] = excluded_types
    if allowed_types:
        kwargs["allowed_types"] = allowed_types
    try:
        return search_pois_nominatim(
            point.latitude,
            point.longitude,
            keywords=list(keywords),
            **kwargs,  # type: ignore[arg-type]
        )
    except Exception as exc:  # noqa: BLE001 - le repli ne doit jamais planter
        logger.warning("Recherche POI Nominatim en échec: {}", exc)
        return []


def _tourism_round(
    point: GeoPoint,
    destination: str,
    *,
    radius: int,
    base_radius: int,
    limit: int,
    expanded: bool,
) -> list[Place]:
    places = _search_by_categories(
        point,
        _TOURISM_CATEGORIES,
        radius_meters=radius,
        limit=limit,
    )
    if not places:
        logger.info(
            "Overpass indisponible ou sans résultat pour '{}' (rayon {} m), "
            "repli sur Nominatim",
            destination,
            radius,
        )
        keywords = _TOURISM_EXPANDED_KEYWORDS if expanded else _TOURISM_KEYWORDS
        places = _fallback_nominatim(
            point,
            keywords,
            radius=radius,
            limit=limit,
            allowed_categories=_TOURISM_ALLOWED_CATEGORIES,
            excluded_types=_EXCLUDED_TOURISM_TYPES,
        )
    return _finalize_places(
        places,
        destination,
        limit,
        point=point,
        radius_meters=radius,
        base_radius_meters=base_radius,
    )


def _search_radii(base_radius: int, *, allow_expansion: bool) -> list[int]:
    if not allow_expansion:
        return [base_radius]
    max_radius = max(
        base_radius,
        min(
            get_settings().tourism_max_radius_meters,
            max(base_radius * 4, 12_000),
        ),
    )
    radii = [base_radius]
    if max_radius > base_radius:
        radii.append(max_radius)
    return radii


def find_tourism_places(
    destination: str,
    radius_meters: int | None = None,
    limit: int = 8,
    *,
    point: GeoPoint | None = None,
) -> list[Place]:
    """Recherche les principaux lieux touristiques d'une destination.

    Si le rayon par défaut ne fournit pas assez de lieux (petites villes ou
    sites naturels à proximité), une seconde recherche élargie est tentée. Les
    lieux hors zone sont systématiquement rejetés et, au-delà du rayon de base,
    leur adresse ou zone administrative doit mentionner la destination.
    """
    point = point or geocode(destination)
    if point is None:
        return []

    base_radius = radius_meters or get_settings().overpass_radius_meters
    allow_expansion = radius_meters is None
    collected: list[Place] = []
    finalized: list[Place] = []
    for radius in _search_radii(base_radius, allow_expansion=allow_expansion):
        expanded = radius > base_radius
        if expanded:
            logger.info(
                "Recherche touristique élargie pour '{}' : rayon {} m",
                destination,
                radius,
            )
        round_places = _tourism_round(
            point,
            destination,
            radius=radius,
            base_radius=base_radius,
            limit=limit,
            expanded=expanded,
        )
        collected.extend(round_places)
        finalized = _finalize_places(
            collected,
            destination,
            limit,
            point=point,
            radius_meters=radius,
            base_radius_meters=base_radius,
        )
        if len(finalized) >= min(limit, 5) or not allow_expansion:
            break
    return finalized[:limit]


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
        places = _fallback_nominatim(
            point,
            _RESTAURANT_KEYWORDS,
            radius=radius,
            limit=query_limit,
            allowed_categories={"amenity"},
        )

    finalized = _finalize_places(
        places,
        destination,
        query_limit,
        point=point,
        radius_meters=radius,
        base_radius_meters=radius,
    )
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
        places = _fallback_nominatim(
            point,
            _ACCOMMODATION_KEYWORDS,
            radius=radius,
            limit=limit,
            allowed_categories={"tourism"},
            allowed_types=_ACCOMMODATION_TYPES,
        )

    return _finalize_places(
        places,
        destination,
        limit,
        point=point,
        radius_meters=radius,
        base_radius_meters=radius,
    )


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

    base_radius = radius_meters or get_settings().overpass_radius_meters
    allow_expansion = radius_meters is None
    collected: list[Place] = []
    finalized: list[Place] = []
    for radius in _search_radii(base_radius, allow_expansion=allow_expansion):
        expanded = radius > base_radius
        places = _search_by_categories(
            point,
            _ACTIVITY_CATEGORIES,
            radius_meters=radius,
            limit=limit,
        )
        if not places:
            logger.info(
                "Overpass indisponible ou sans résultat pour '{}' (rayon {} m), "
                "repli sur Nominatim",
                destination,
                radius,
            )
            keywords = (
                _TOURISM_EXPANDED_KEYWORDS if expanded else _ACTIVITY_KEYWORDS
            )
            places = _fallback_nominatim(
                point,
                keywords,
                radius=radius,
                limit=limit,
                allowed_categories=_TOURISM_ALLOWED_CATEGORIES,
                allowed_types=None if expanded else _ACTIVITY_TYPES,
            )
        round_places = _finalize_places(
            places,
            destination,
            limit,
            point=point,
            radius_meters=radius,
            base_radius_meters=base_radius,
        )
        collected.extend(round_places)
        finalized = _finalize_places(
            collected,
            destination,
            limit,
            point=point,
            radius_meters=radius,
            base_radius_meters=base_radius,
        )
        if len(finalized) >= min(limit, 5) or not allow_expansion:
            break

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
