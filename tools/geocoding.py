"""Client de géocodage et de recherche de lieux basé sur Nominatim (OSM)."""

import math
import time
from datetime import UTC, datetime

import httpx
from loguru import logger

from backend.core.config import get_settings
from tools.models import GeoPoint, Place
from tools.normalization import build_osm_url, extract_availability, extract_price

# Politique d'utilisation Nominatim : au plus une requête par seconde
NOMINATIM_MIN_INTERVAL_SECONDS = 1.0


def geocode(destination: str) -> GeoPoint | None:
    """Transforme un nom de lieu en coordonnées GPS via Nominatim.

    Retourne None si le lieu est introuvable ou si le service est indisponible.
    """
    destination = destination.strip()
    if not destination:
        return None

    settings = get_settings()
    url = f"{settings.nominatim_url.rstrip('/')}/search"
    params = {
        "q": destination,
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 0,
    }
    headers = {"User-Agent": settings.nominatim_user_agent}

    try:
        response = httpx.get(
            url,
            params=params,
            headers=headers,
            timeout=settings.http_timeout_seconds,
        )
        response.raise_for_status()
        results = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Géocodage Nominatim impossible pour '{}': {}", destination, exc)
        return None

    if not results:
        logger.info("Aucun résultat Nominatim pour '{}'", destination)
        return None

    first = results[0]
    try:
        return GeoPoint(
            latitude=float(first["lat"]),
            longitude=float(first["lon"]),
            display_name=first.get("display_name"),
        )
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Réponse Nominatim invalide pour '{}': {}", destination, exc)
        return None


def _build_viewbox(latitude: float, longitude: float, radius_meters: int) -> str:
    """Construit une bounding box Nominatim autour d'un point GPS."""
    lat_delta = radius_meters / 111_320.0
    cos_lat = max(math.cos(math.radians(latitude)), 0.01)
    lon_delta = radius_meters / (111_320.0 * cos_lat)
    left = longitude - lon_delta
    right = longitude + lon_delta
    top = latitude + lat_delta
    bottom = latitude - lat_delta
    return f"{left},{top},{right},{bottom}"


def search_pois_nominatim(
    latitude: float,
    longitude: float,
    keywords: list[str],
    radius_meters: int,
    limit: int = 8,
    allowed_categories: set[str] | None = None,
    excluded_types: set[str] | None = None,
    allowed_types: set[str] | None = None,
) -> list[Place]:
    """Recherche des POI dans une zone bornée via Nominatim.

    Sert de source de repli fiable lorsque l'API Overpass est indisponible.
    Les résultats sont filtrés par catégorie et/ou type lorsque des filtres
    sont fournis, afin de ne retourner que la famille de lieux demandée.
    """
    settings = get_settings()
    url = f"{settings.nominatim_url.rstrip('/')}/search"
    headers = {"User-Agent": settings.nominatim_user_agent}
    viewbox = _build_viewbox(latitude, longitude, radius_meters)

    places: list[Place] = []
    seen_names: set[str] = set()

    for index, keyword in enumerate(keywords):
        if index > 0:
            time.sleep(NOMINATIM_MIN_INTERVAL_SECONDS)
        if len(places) >= limit:
            break

        params = {
            "q": keyword,
            "format": "jsonv2",
            "viewbox": viewbox,
            "bounded": 1,
            "limit": limit,
            "addressdetails": 0,
            "extratags": 1,
        }
        try:
            response = httpx.get(
                url,
                params=params,
                headers=headers,
                timeout=settings.http_timeout_seconds,
            )
            response.raise_for_status()
            results = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning(
                "Recherche POI Nominatim impossible pour '{}': {}", keyword, exc
            )
            continue

        if not isinstance(results, list):
            continue

        for item in results:
            category_group = item.get("category")
            if allowed_categories and category_group not in allowed_categories:
                continue
            item_type = item.get("type")
            if allowed_types and item_type not in allowed_types:
                continue
            if excluded_types and item_type in excluded_types:
                continue

            display_name = item.get("display_name") or ""
            # Un POI sans nom ne doit pas être publié avec le nom de la ville
            # déduit de `display_name` : cela inventerait une information.
            name = (item.get("name") or "").strip()
            if not name or name in seen_names:
                continue

            try:
                point_lat = float(item["lat"])
                point_lon = float(item["lon"])
            except (KeyError, TypeError, ValueError):
                continue

            extratags = item.get("extratags") or {}
            place_category = item.get("type") or category_group or "place"
            description = (
                extratags.get("description")
                or extratags.get("description:fr")
                or extratags.get("description:en")
            )
            osm_id = item.get("osm_id")
            try:
                osm_id = int(osm_id) if osm_id is not None else None
            except (TypeError, ValueError):
                osm_id = None
            osm_type = item.get("osm_type")
            price, price_currency = extract_price(extratags)
            seen_names.add(name)
            places.append(
                Place(
                    name=name,
                    category=str(place_category),
                    latitude=point_lat,
                    longitude=point_lon,
                    description=description,
                    address=display_name or None,
                    website=extratags.get("website")
                    or extratags.get("contact:website"),
                    opening_hours=extratags.get("opening_hours"),
                    cuisine=extratags.get("cuisine"),
                    price=price,
                    price_currency=price_currency,
                    availability=extract_availability(extratags),
                    source="openstreetmap-nominatim",
                    source_name="OpenStreetMap (Nominatim)",
                    source_url=build_osm_url(osm_type, osm_id),
                    retrieved_at=datetime.now(UTC),
                    osm_type=osm_type,
                    osm_id=osm_id,
                )
            )
            if len(places) >= limit:
                break

    return places
