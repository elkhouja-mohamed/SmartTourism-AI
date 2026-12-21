"""Client de géocodage et de recherche de lieux basé sur Nominatim (OSM)."""

from __future__ import annotations

import math
import re
import threading
import time
import unicodedata
from datetime import UTC, datetime
from typing import Any

import httpx
from loguru import logger

from backend.core.config import get_settings
from tools.models import GeoPoint, Place
from tools.normalization import (
    build_osm_url,
    destination_matches_text,
    extract_availability,
    extract_price,
    haversine_distance_meters,
    normalize_name_key,
    simplify_address,
    strip_non_latin,
)

# Politique d'utilisation Nominatim : au plus une requête par seconde.
NOMINATIM_MIN_INTERVAL_SECONDS = 1.0
NOMINATIM_CACHE_TTL_SECONDS = 6 * 60 * 60
NOMINATIM_MAX_ATTEMPTS = 3

_THROTTLE_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0
_GEOCODE_CACHE: dict[str, tuple[float, GeoPoint]] = {}
_CACHE_LOCK = threading.Lock()

# Noms de lieux naturels que Nominatim peut renvoyer avec une catégorie
# technique (route, cours d'eau) mais qui restent des sites touristiques.
_NATURAL_NAME_HINTS = (
    "gorge",
    "gorges",
    "vallee",
    "valley",
    "canyon",
    "montagne",
    "mountain",
    "oasis",
    "palmeraie",
    "cascade",
    "waterfall",
    "source",
    "spring",
    "lac",
    "lake",
    "desert",
    "dunes",
    "foret",
    "forest",
    "reserve",
    "parc national",
    "belvedere",
    "panorama",
    "scenic",
    "point de vue",
    "doigts",
    "roche",
    "rock",
    "cliff",
    "falaise",
    "grotte",
    "cave",
    "riviere",
    "river",
)

_NATURAL_WATER_TYPES = {
    "river",
    "stream",
    "waterfall",
    "spring",
    "canal",
    "lake",
    "reservoir",
    "bay",
    "beach",
}

_SETTLEMENT_TYPES = {
    "city",
    "town",
    "village",
    "hamlet",
    "municipality",
    "administrative",
    "county",
    "state",
    "region",
    "country",
    "suburb",
    "neighbourhood",
    "locality",
    "island",
    "place",
}


def clear_geocode_cache() -> None:
    """Vide le cache de géocodage (utile pour les tests)."""
    with _CACHE_LOCK:
        _GEOCODE_CACHE.clear()


def _throttle() -> None:
    """Respecte la limite d'une requête Nominatim par seconde."""
    global _LAST_REQUEST_AT
    with _THROTTLE_LOCK:
        now = time.monotonic()
        wait = NOMINATIM_MIN_INTERVAL_SECONDS - (now - _LAST_REQUEST_AT)
        if wait > 0:
            time.sleep(wait)
        _LAST_REQUEST_AT = time.monotonic()


def _clean_destination(destination: str) -> str:
    text = unicodedata.normalize("NFC", destination or "")
    text = text.replace("’", "'").replace("`", "'")
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" \t\r\n,;:?!")


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(char for char in normalized if not unicodedata.combining(char))


def _destination_variants(destination: str) -> list[str]:
    """Construit des variantes de requête tolérantes aux accents/espaces."""
    base_variants = [
        destination,
        destination.title(),
        _strip_accents(destination),
        _strip_accents(destination).title(),
        destination.replace("-", " "),
        _strip_accents(destination).replace("-", " "),
        destination.replace("'", " "),
        _strip_accents(destination).replace("'", " "),
    ]
    variants: list[str] = []
    seen: set[str] = set()
    for candidate in base_variants:
        cleaned = _clean_destination(candidate)
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            variants.append(cleaned)
    return variants


def _is_settlement(candidate: dict[str, Any]) -> bool:
    addresstype = str(candidate.get("addresstype") or "").lower()
    category = str(candidate.get("category") or "").lower()
    place_type = str(candidate.get("type") or "").lower()
    return (
        addresstype in _SETTLEMENT_TYPES
        or place_type in _SETTLEMENT_TYPES
        or category in {"boundary", "place"}
    )


def _select_geocode_candidate(
    destination: str,
    results: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Sélectionne le résultat Nominatim cohérent avec la destination demandée."""
    matched: list[tuple[int, dict[str, Any]]] = []
    for candidate in results:
        if not isinstance(candidate, dict):
            continue
        name = str(candidate.get("name") or "")
        display_name = str(candidate.get("display_name") or "")
        if not destination_matches_text(destination, f"{name} {display_name}"):
            continue
        score = 2 if _is_settlement(candidate) else 1
        if normalize_name_key(destination) == normalize_name_key(name):
            score += 2
        matched.append((score, candidate))
    if not matched:
        return None
    matched.sort(key=lambda item: item[0], reverse=True)
    return matched[0][1]


def _request_nominatim(
    url: str,
    params: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    *,
    context: str,
) -> Any:
    """Exécute une requête Nominatim avec throttling et nouvelles tentatives."""
    last_error: Exception | None = None
    for attempt in range(NOMINATIM_MAX_ATTEMPTS):
        if attempt > 0:
            time.sleep(min(2.0, 0.25 * attempt))
        _throttle()
        try:
            response = httpx.get(
                url,
                params=params,
                headers=headers,
                timeout=timeout,
            )
            status_code = getattr(response, "status_code", 200)
            if isinstance(status_code, int) and (
                status_code == 429 or status_code >= 500
            ):
                last_error = httpx.HTTPStatusError(
                    f"HTTP {status_code}",
                    request=httpx.Request("GET", url),
                    response=response,  # type: ignore[arg-type]
                )
                if attempt < NOMINATIM_MAX_ATTEMPTS - 1:
                    logger.warning(
                        "Nominatim temporairement indisponible ({}) pour {} "
                        "(HTTP {}, tentative {}/{}).",
                        context,
                        params.get("q", ""),
                        status_code,
                        attempt + 1,
                        NOMINATIM_MAX_ATTEMPTS,
                    )
                    continue
                raise last_error
            response.raise_for_status()
            return response.json()
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
            last_error = exc
            if attempt < NOMINATIM_MAX_ATTEMPTS - 1:
                logger.warning(
                    "Échec réseau Nominatim pour {} ({}, tentative {}/{}): {}",
                    params.get("q", ""),
                    context,
                    attempt + 1,
                    NOMINATIM_MAX_ATTEMPTS,
                    exc,
                )
                continue
            raise
        except httpx.HTTPStatusError as exc:
            last_error = exc
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in {429, 500, 502, 503, 504} and (
                attempt < NOMINATIM_MAX_ATTEMPTS - 1
            ):
                logger.warning(
                    "Nominatim en erreur HTTP {} pour {} (tentative {}/{}).",
                    status_code,
                    params.get("q", ""),
                    attempt + 1,
                    NOMINATIM_MAX_ATTEMPTS,
                )
                continue
            raise
        except ValueError:
            raise
    if last_error is not None:
        raise last_error
    return None


def geocode(destination: str) -> GeoPoint | None:
    """Transforme un nom de lieu en coordonnées GPS via Nominatim.

    Le géocodage est mis en cache, limité en débit et retenté en cas d'erreur
    temporaire. Plusieurs variantes (accents, tirets, apostrophes) sont
    essayées ; chaque résultat est validé contre la destination demandée pour
    éviter de géocoder une ville homonyme située dans un autre pays.
    """
    destination = _clean_destination(destination)
    if not destination:
        return None

    cache_key = normalize_name_key(destination)
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _GEOCODE_CACHE.get(cache_key)
        if cached and cached[0] > now:
            return cached[1]

    settings = get_settings()
    url = f"{settings.nominatim_url.rstrip('/')}/search"
    headers = {
        "User-Agent": settings.nominatim_user_agent,
        "Accept-Language": "fr,en",
    }
    variants = _destination_variants(destination)

    for variant in variants:
        params = {
            "q": variant,
            "format": "jsonv2",
            "limit": 5,
            "addressdetails": 1,
            "accept-language": "fr,en",
        }
        try:
            results = _request_nominatim(
                url,
                params,
                headers,
                settings.http_timeout_seconds,
                context="geocode",
            )
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning(
                "Géocodage Nominatim impossible pour '{}' (variante '{}'): {}",
                destination,
                variant,
                exc,
            )
            # Une panne réseau ou serveur ne dépend pas de la variante du nom :
            # inutile de réessayer toutes les écritures et de ralentir la réponse.
            break

        if not isinstance(results, list) or not results:
            logger.debug(
                "Aucun résultat Nominatim pour '{}' (variante '{}')",
                destination,
                variant,
            )
            continue

        candidate = _select_geocode_candidate(destination, results)
        if candidate is None:
            logger.warning(
                "Résultats Nominatim incohérents pour '{}' (variante '{}'): {}",
                destination,
                variant,
                ", ".join(
                    str(item.get("display_name") or item.get("name") or "")
                    for item in results[:3]
                    if isinstance(item, dict)
                ),
            )
            continue

        try:
            point = GeoPoint(
                latitude=float(candidate["lat"]),
                longitude=float(candidate["lon"]),
                display_name=strip_non_latin(
                    str(candidate.get("display_name") or "")
                )
                or None,
            )
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning(
                "Réponse Nominatim invalide pour '{}': {}",
                destination,
                exc,
            )
            continue

        with _CACHE_LOCK:
            _GEOCODE_CACHE[cache_key] = (
                time.monotonic() + NOMINATIM_CACHE_TTL_SECONDS,
                point,
            )
        logger.info(
            "Destination '{}' géocodée via Nominatim: {:.5f}, {:.5f}",
            destination,
            point.latitude,
            point.longitude,
        )
        return point

    logger.warning("Destination introuvable via Nominatim : '{}'", destination)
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


def _looks_natural(name: str) -> bool:
    normalized = normalize_name_key(name)
    if not normalized:
        return False
    return any(hint in normalized for hint in _NATURAL_NAME_HINTS)


def _is_natural_feature(category_group: str, item_type: str, name: str) -> bool:
    if category_group == "natural":
        return True
    if category_group == "waterway":
        return item_type in _NATURAL_WATER_TYPES or _looks_natural(name)
    if category_group == "highway":
        return _looks_natural(name)
    return False


def _parse_nominatim_poi(
    item: dict[str, Any],
    *,
    latitude: float,
    longitude: float,
    radius_meters: int,
    allowed_categories: set[str] | None,
    excluded_types: set[str] | None,
    allowed_types: set[str] | None,
) -> Place | None:
    """Valide et convertit un résultat POI Nominatim en modèle Place."""
    category_group = str(item.get("category") or "")
    item_type = str(item.get("type") or "")
    display_name = str(item.get("display_name") or "")
    name = strip_non_latin(str(item.get("name") or ""))
    if not name:
        # Un POI sans nom ne doit pas être publié avec le nom de la ville
        # déduit de `display_name` : cela inventerait une information.
        return None
    if allowed_categories and category_group not in allowed_categories:
        return None
    if allowed_types and item_type not in allowed_types:
        return None
    if excluded_types and item_type in excluded_types:
        return None

    natural_feature = _is_natural_feature(category_group, item_type, name)
    if category_group in {"highway", "waterway", "natural"} and not natural_feature:
        return None

    try:
        point_lat = float(item["lat"])
        point_lon = float(item["lon"])
    except (KeyError, TypeError, ValueError):
        return None

    # La bounding box Nominatim est rectangulaire : ses coins peuvent dépasser
    # le rayon demandé. On applique donc un contrôle de distance strict.
    if (
        haversine_distance_meters(latitude, longitude, point_lat, point_lon)
        > radius_meters
    ):
        return None

    osm_id = item.get("osm_id")
    try:
        osm_id = int(osm_id) if osm_id is not None else None
    except (TypeError, ValueError):
        osm_id = None
    osm_type = item.get("osm_type")
    extratags = item.get("extratags") or {}
    if not isinstance(extratags, dict):
        extratags = {}
    address_details = item.get("address") or {}
    if not isinstance(address_details, dict):
        address_details = {}

    city_value = (
        address_details.get("city")
        or address_details.get("town")
        or address_details.get("village")
        or address_details.get("municipality")
    )
    if city_value:
        city_value = strip_non_latin(str(city_value)) or None
    else:
        city_value = None
    administrative_parts = [
        strip_non_latin(str(address_details.get(key)))
        for key in (
            "municipality",
            "county",
            "state_district",
            "state",
        )
        if address_details.get(key)
    ]
    administrative_area = (
        ", ".join(dict.fromkeys(part for part in administrative_parts if part))
        or None
    )
    address = simplify_address(
        display_name or None,
        city=city_value,
        place_name=name,
        address_details=address_details or None,
    )

    place_category = "natural" if natural_feature else (
        item_type or category_group or "place"
    )
    description = (
        extratags.get("description:fr")
        or extratags.get("description")
        or extratags.get("description:en")
    )
    price, price_currency = extract_price(extratags)
    return Place(
        name=name,
        category=str(place_category),
        latitude=point_lat,
        longitude=point_lon,
        description=description,
        city=city_value,
        administrative_area=administrative_area,
        address=address,
        website=extratags.get("website") or extratags.get("contact:website"),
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
    Les résultats de chaque mot-clé sont alternés (round-robin) afin d'obtenir
    des catégories variées (musées, monuments, jardins, points de vue, sites
    naturels) au lieu de saturer la limite avec le premier mot-clé.
    """
    settings = get_settings()
    url = f"{settings.nominatim_url.rstrip('/')}/search"
    headers = {
        "User-Agent": settings.nominatim_user_agent,
        "Accept-Language": "fr,en",
    }
    viewbox = _build_viewbox(latitude, longitude, radius_meters)
    keywords = [keyword.strip() for keyword in keywords if keyword and keyword.strip()]
    if not keywords or limit <= 0:
        return []

    per_keyword = max(1, min(4, limit // len(keywords) + 2))
    buckets: list[list[Place]] = []
    seen_names: set[str] = set()
    seen_osm: set[tuple[str | None, int | None]] = set()

    for keyword in keywords:
        params = {
            "q": keyword,
            "format": "jsonv2",
            "viewbox": viewbox,
            "bounded": 1,
            "limit": per_keyword,
            "addressdetails": 1,
            "extratags": 1,
            "accept-language": "fr,en",
        }
        try:
            results = _request_nominatim(
                url,
                params,
                headers,
                settings.http_timeout_seconds,
                context="poi",
            )
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning(
                "Recherche POI Nominatim impossible pour '{}': {}", keyword, exc
            )
            buckets.append([])
            continue

        bucket: list[Place] = []
        if isinstance(results, list):
            for item in results:
                if not isinstance(item, dict):
                    continue
                place = _parse_nominatim_poi(
                    item,
                    latitude=latitude,
                    longitude=longitude,
                    radius_meters=radius_meters,
                    allowed_categories=allowed_categories,
                    excluded_types=excluded_types,
                    allowed_types=allowed_types,
                )
                if place is None:
                    continue
                name_key = normalize_name_key(place.name)
                osm_key = (
                    (place.osm_type, place.osm_id)
                    if place.osm_id is not None
                    else None
                )
                if name_key in seen_names or (osm_key and osm_key in seen_osm):
                    continue
                seen_names.add(name_key)
                if osm_key:
                    seen_osm.add(osm_key)
                bucket.append(place)
                if len(bucket) >= per_keyword:
                    break
        buckets.append(bucket)

    places: list[Place] = []
    for index in range(per_keyword):
        for bucket in buckets:
            if index < len(bucket):
                places.append(bucket[index])
                if len(places) >= limit:
                    return places
    return places
