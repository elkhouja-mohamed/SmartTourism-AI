"""Client Overpass API pour interroger les données OpenStreetMap."""

import time
from datetime import UTC, datetime
from typing import Any

import httpx
from loguru import logger

from backend.core.config import get_settings
from tools.models import Place
from tools.normalization import (
    build_osm_url,
    extract_availability,
    extract_price,
    haversine_distance_meters,
)

# Après un échec de toutes les instances, on évite de les réinterroger
# immédiatement (circuit breaker) pour ne pas ralentir chaque requête.
OVERPASS_COOLDOWN_SECONDS = 60.0
_overpass_unavailable_until = 0.0


def reset_overpass_state() -> None:
    """Réinitialise l'état du circuit breaker (utile pour les tests)."""
    global _overpass_unavailable_until
    _overpass_unavailable_until = 0.0

# Filtres Overpass QL par famille de lieux
CATEGORY_FILTERS: dict[str, str] = {
    "tourism": '["tourism"~"attraction|museum|monument|viewpoint|artwork|gallery|zoo|theme_park"]',
    "historic": '["historic"]',
    "leisure": '["leisure"~"park|garden|nature_reserve|beach_resort|marina"]',
    "natural": (
        '["natural"~"peak|spring|waterfall|cave_entrance|valley|rock|cliff|'
        'beach|wood|heath|scrub|wetland|dune|glacier|volcano"]'
    ),
    "restaurant": '["amenity"~"restaurant|cafe|fast_food|bar|pub"]',
    "accommodation": (
        '["tourism"~"hotel|hostel|guest_house|motel|apartment|'
        'camp_site|caravan_site|chalet|alpine_hut"]'
    ),
    "activity": (
        '["tourism"~"attraction|museum|monument|viewpoint|artwork|gallery|'
        'zoo|theme_park"]'
    ),
    "leisure_activity": (
        '["leisure"~"park|garden|nature_reserve|beach_resort|marina|'
        'sports_centre|water_park|bowling_alley|fitness_centre|golf_course|'
        'amusement_arcade|escape_game"]'
    ),
}


# Instance publique de repli si l'instance principale est indisponible.
# Les instances kumi.systems et private.coffee renvoient actuellement une
# erreur serveur interne, elles ne sont donc plus utilisées.
FALLBACK_OVERPASS_URLS = [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]


def build_around_query(
    category: str,
    latitude: float,
    longitude: float,
    radius_meters: int,
    limit: int | None = None,
) -> str:
    """Construit une requête Overpass QL autour d'un point."""
    filter_expr = CATEGORY_FILTERS.get(category)
    if filter_expr is None:
        raise ValueError(f"Catégorie Overpass inconnue: {category}")

    # Limite côté serveur pour réduire la charge et le temps de réponse
    out_clause = f"out center {limit};" if limit else "out center 20;"
    return (
        "[out:json][timeout:25];"
        f"nwr{filter_expr}(around:{radius_meters},{latitude},{longitude});"
        f"{out_clause}"
    )


def query_overpass(query: str) -> list[dict[str, Any]]:
    """Exécute une requête Overpass QL avec repli sur d'autres instances."""
    global _overpass_unavailable_until

    settings = get_settings()
    if not settings.overpass_enabled:
        logger.debug("Overpass désactivé par configuration, repli immédiat.")
        return []

    if time.monotonic() < _overpass_unavailable_until:
        logger.debug("Overpass en cooldown, requête ignorée temporairement.")
        return []
    headers = {
        "User-Agent": settings.nominatim_user_agent,
        "Accept": "application/json",
    }
    endpoints = list(
        dict.fromkeys([settings.overpass_url, *FALLBACK_OVERPASS_URLS])
    )

    for endpoint in endpoints:
        try:
            response = httpx.post(
                endpoint,
                data={"data": query},
                headers=headers,
                timeout=settings.overpass_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            elements = payload.get("elements", [])
            return elements if isinstance(elements, list) else []
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Overpass '{}' en échec: {}", endpoint, exc)

    logger.error(
        "Toutes les instances Overpass ont échoué (repli Nominatim, pause {}s).",
        int(OVERPASS_COOLDOWN_SECONDS),
    )
    _overpass_unavailable_until = time.monotonic() + OVERPASS_COOLDOWN_SECONDS
    return []


def _parse_element(element: dict[str, Any]) -> Place | None:
    """Convertit un élément Overpass en modèle Place."""
    tags = element.get("tags") or {}
    name = tags.get("name")
    if not name:
        return None

    latitude = element.get("lat")
    longitude = element.get("lon")
    if latitude is None or longitude is None:
        center = element.get("center") or {}
        latitude = center.get("lat")
        longitude = center.get("lon")
    if latitude is None or longitude is None:
        return None

    category = (
        tags.get("tourism")
        or tags.get("amenity")
        or tags.get("historic")
        or tags.get("leisure")
        or tags.get("natural")
        or "place"
    )

    address_parts = [
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:city"),
    ]
    address = ", ".join(part for part in address_parts if part) or tags.get("address")

    description = (
        tags.get("description")
        or tags.get("description:fr")
        or tags.get("description:en")
    )
    osm_id = element.get("id")
    try:
        osm_id = int(osm_id) if osm_id is not None else None
    except (TypeError, ValueError):
        osm_id = None

    price, price_currency = extract_price(tags)
    source_url = build_osm_url(element.get("type"), osm_id)

    return Place(
        name=name,
        category=str(category),
        latitude=float(latitude),
        longitude=float(longitude),
        description=description,
        city=tags.get("addr:city"),
        administrative_area=", ".join(
            part
            for part in (
                tags.get("addr:county"),
                tags.get("addr:state"),
            )
            if part
        )
        or None,
        address=address,
        website=tags.get("website") or tags.get("contact:website"),
        opening_hours=tags.get("opening_hours"),
        cuisine=tags.get("cuisine"),
        price=price,
        price_currency=price_currency,
        availability=extract_availability(tags),
        source="openstreetmap",
        source_name="OpenStreetMap (Overpass)",
        source_url=source_url,
        retrieved_at=datetime.now(UTC),
        osm_type=element.get("type"),
        osm_id=osm_id,
    )


def search_places(
    latitude: float,
    longitude: float,
    category: str,
    radius_meters: int | None = None,
    limit: int = 8,
) -> list[Place]:
    """Recherche des lieux OSM autour d'un point GPS."""
    settings = get_settings()
    radius = radius_meters or settings.overpass_radius_meters
    query = build_around_query(category, latitude, longitude, radius, limit=limit)
    elements = query_overpass(query)

    places: list[Place] = []
    seen_names: set[str] = set()
    for element in elements:
        place = _parse_element(element)
        if place is None or place.name in seen_names:
            continue
        distance = haversine_distance_meters(
            latitude,
            longitude,
            place.latitude,
            place.longitude,
        )
        if distance > radius:
            continue
        seen_names.add(place.name)
        places.append(place)
        if len(places) >= limit:
            break
    return places
