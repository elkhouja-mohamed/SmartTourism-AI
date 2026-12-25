"""Calcul des distances et temps de déplacement réels via OSRM/OpenStreetMap.

Le service de routage OSRM fournit un itinéraire réellement routé (distance et
durée) pour une suite de points. Lorsque le service est indisponible, désactivé
ou que les coordonnées sont inexploitables, un repli explicite est produit à
partir de la distance haversine et de vitesses moyennes : il est toujours marqué
``is_estimate=True`` afin de ne jamais le présenter comme une mesure réelle.
"""

from __future__ import annotations

import math
import threading
import time
from copy import deepcopy
from datetime import UTC, datetime
from itertools import pairwise
from typing import Any, Literal
from urllib.parse import quote, unquote, urlsplit

import httpx
from loguru import logger
from pydantic import BaseModel

from backend.core.config import get_settings
from tools.normalization import coordinates_are_valid, haversine_distance_meters

TravelMode = Literal["foot", "bike", "car"]

_MODE_ALIASES: dict[str, TravelMode] = {
    "foot": "foot",
    "walk": "foot",
    "walking": "foot",
    "a pied": "foot",
    "à pied": "foot",
    "pied": "foot",
    "bike": "bike",
    "bicycle": "bike",
    "cycling": "bike",
    "velo": "bike",
    "vélo": "bike",
    "car": "car",
    "driving": "car",
    "drive": "car",
    "voiture": "car",
    "taxi": "car",
}

# Profils OSRM et URL de base associée (les profils piéton/vélo sont exposés
# par l'instance OpenStreetMap allemande, le profil voiture par OSRM public).
_MODE_CONFIG: dict[TravelMode, tuple[str, str]] = {
    "foot": ("foot", "routing_foot_url"),
    "bike": ("bike", "routing_bike_url"),
    "car": ("driving", "routing_car_url"),
}

# Moteurs de calcul proposés par le site openstreetmap.org pour ses liens
# d'itinéraires lisibles (mêmes profils FOSSGIS/OSRM que le routage).
_OSM_DIRECTIONS_ENGINE: dict[TravelMode, str] = {
    "foot": "fossgis_osrm_foot",
    "bike": "fossgis_osrm_bike",
    "car": "fossgis_osrm_car",
}

# Hypothèses de repli clairement identifiées (jamais présentées comme réelles).
_FALLBACK_SPEED_KMH: dict[TravelMode, float] = {
    "foot": 4.5,
    "bike": 14.0,
    "car": 25.0,
}
_FALLBACK_ROAD_FACTOR: dict[TravelMode, float] = {
    "foot": 1.25,
    "bike": 1.2,
    "car": 1.35,
}

_ROUTING_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_CACHE_LOCK = threading.Lock()
_UNAVAILABLE_UNTIL = 0.0
_LAST_REQUEST_AT = 0.0
_REQUEST_LOCK = threading.Lock()


class TravelLeg(BaseModel):
    """Segment de déplacement entre deux étapes d'une journée."""

    from_name: str | None = None
    to_name: str | None = None
    mode: TravelMode = "foot"
    distance_km: float | None = None
    duration_minutes: float | None = None
    is_estimate: bool = False
    source: str = "osrm"
    source_name: str = "OSRM (OpenStreetMap)"
    # Lien utilisateur lisible vers la carte/itinéraire OpenStreetMap.
    source_url: str | None = None
    # Endpoint brut OSRM conservé pour la traçabilité technique uniquement.
    source_api_url: str | None = None
    status: Literal["ok", "fallback", "unavailable"] = "ok"
    note: str | None = None
    retrieved_at: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def reset_routing_state() -> None:
    """Réinitialise le cache et le disjoncteur de routage (utile aux tests)."""
    global _UNAVAILABLE_UNTIL, _LAST_REQUEST_AT
    with _CACHE_LOCK:
        _ROUTING_CACHE.clear()
    with _REQUEST_LOCK:
        _UNAVAILABLE_UNTIL = 0.0
        _LAST_REQUEST_AT = 0.0


def normalize_mode(mode: str | None) -> TravelMode:
    """Normalise un mode de déplacement (foot/bike/car)."""
    if not mode:
        mode = get_settings().default_travel_mode
    cleaned = str(mode).strip().lower()
    normalized = _MODE_ALIASES.get(cleaned)
    if normalized is None:
        raise ValueError(
            "Mode de déplacement inconnu : utilisez foot, bike ou car."
        )
    return normalized


def _points_with_coordinates(
    points: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool]:
    cleaned: list[dict[str, Any]] = []
    valid = True
    for point in points:
        if not isinstance(point, dict):
            continue
        cleaned.append(point)
        if not coordinates_are_valid(point.get("latitude"), point.get("longitude")):
            valid = False
    return cleaned, valid


def _base_leg(
    origin: dict[str, Any],
    destination: dict[str, Any],
    mode: TravelMode,
) -> dict[str, Any]:
    return TravelLeg(
        from_name=str(origin.get("name") or "") or None,
        to_name=str(destination.get("name") or "") or None,
        mode=mode,
    ).as_dict()


def _estimate_legs(
    points: list[dict[str, Any]],
    mode: TravelMode,
    *,
    reason: str,
    status: Literal["fallback", "unavailable"] = "fallback",
) -> list[dict[str, Any]]:
    legs: list[dict[str, Any]] = []
    retrieved_at = datetime.now(UTC)
    for origin, destination in pairwise(points):
        leg = _base_leg(origin, destination, mode)
        leg["retrieved_at"] = retrieved_at.isoformat()
        if not (
            coordinates_are_valid(origin.get("latitude"), origin.get("longitude"))
            and coordinates_are_valid(
                destination.get("latitude"), destination.get("longitude")
            )
        ):
            leg.update(
                {
                    "status": "unavailable",
                    "is_estimate": True,
                    "source": "unavailable",
                    "source_name": "Coordonnées indisponibles",
                    "note": "Coordonnées GPS manquantes ou invalides.",
                }
            )
            legs.append(leg)
            continue
        direct_km = haversine_distance_meters(
            float(origin["latitude"]),
            float(origin["longitude"]),
            float(destination["latitude"]),
            float(destination["longitude"]),
        ) / 1000.0
        distance_km = direct_km * _FALLBACK_ROAD_FACTOR[mode]
        duration_minutes = (distance_km / _FALLBACK_SPEED_KMH[mode]) * 60.0
        leg.update(
            {
                "distance_km": round(distance_km, 3),
                "duration_minutes": round(duration_minutes, 1),
                "is_estimate": True,
                "source": "haversine-estimate",
                "source_name": "Estimation haversine (itinéraire non routé)",
                "source_url": None,
                "status": status,
                "note": reason,
            }
        )
        legs.append(leg)
    return legs


def _cache_key(points: list[dict[str, Any]], mode: TravelMode) -> str:
    coordinates = ",".join(
        f"{float(point['latitude']):.5f},{float(point['longitude']):.5f}"
        for point in points
    )
    return f"{mode}:{coordinates}"


def _build_request_url(points: list[dict[str, Any]], mode: TravelMode) -> str:
    settings = get_settings()
    profile, url_attribute = _MODE_CONFIG[mode]
    base_url = str(getattr(settings, url_attribute)).rstrip("/")
    coordinates = ";".join(
        f"{float(point['longitude']):.6f},{float(point['latitude']):.6f}"
        for point in points
    )
    return (
        f"{base_url}/route/v1/{profile}/{coordinates}"
        "?overview=false&steps=false&alternatives=false"
    )


def build_directions_url(
    points: list[dict[str, Any]],
    mode: str | None = "foot",
) -> str | None:
    """Construit une URL OpenStreetMap Directions lisible pour une suite de points.

    Le site OpenStreetMap attend des coordonnées ``latitude,longitude`` séparées
    par des points-virgules (à ne pas confondre avec l'ordre ``longitude,latitude``
    de l'API OSRM). Retourne ``None`` si moins de deux points sont exploitables.
    """
    normalized_mode = normalize_mode(mode)
    route_parts: list[str] = []
    for point in points:
        if not isinstance(point, dict) or not coordinates_are_valid(
            point.get("latitude"), point.get("longitude")
        ):
            return None
        route_parts.append(
            f"{float(point['latitude']):.6f},{float(point['longitude']):.6f}"
        )
    if len(route_parts) < 2:
        return None
    engine = _OSM_DIRECTIONS_ENGINE[normalized_mode]
    route = quote(";".join(route_parts), safe=";,")
    return (
        "https://www.openstreetmap.org/directions"
        f"?engine={engine}&route={route}"
    )


_OSRM_PROFILE_TO_MODE: dict[str, TravelMode] = {
    "foot": "foot",
    "walking": "foot",
    "walk": "foot",
    "bike": "bike",
    "cycling": "bike",
    "bicycle": "bike",
    "driving": "car",
    "car": "car",
}
_USER_ROUTING_URL_KEYS = ("source_url", "price_source_url", "url")


def normalize_routing_url(url: Any) -> Any:
    """Convertit une ancienne URL d'API OSRM en lien OpenStreetMap lisible.

    Les programmes déjà enregistrés avant la correction peuvent contenir des
    endpoints JSON bruts dans ``source_url``/``url``. La fonction ne touche pas
    aux autres URL et laisse ``source_api_url`` intacte (traçabilité technique).
    """
    if not isinstance(url, str):
        return url
    cleaned = url.strip()
    if not cleaned:
        return url
    try:
        parsed = urlsplit(cleaned)
    except ValueError:
        return url
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return url
    if parsed.netloc.endswith("openstreetmap.org") and parsed.path.rstrip(
        "/"
    ) == "/directions":
        return cleaned
    parts = [unquote(part) for part in parsed.path.split("/") if part]
    try:
        route_index = parts.index("route")
    except ValueError:
        return url
    if (
        len(parts) < route_index + 4
        or parts[route_index + 1] != "v1"
    ):
        return url
    mode = _OSRM_PROFILE_TO_MODE.get(parts[route_index + 2].lower())
    if mode is None:
        return url
    points: list[dict[str, float]] = []
    for raw_chunk in parts[route_index + 3].split(";"):
        coordinates = raw_chunk.split(",")
        if len(coordinates) != 2:
            return url
        try:
            longitude = float(coordinates[0])
            latitude = float(coordinates[1])
        except (TypeError, ValueError):
            return url
        if not coordinates_are_valid(latitude, longitude):
            return url
        points.append({"latitude": latitude, "longitude": longitude})
    return build_directions_url(points, mode) or url


def normalize_routing_urls(value: Any) -> Any:
    """Normalise récursivement les URL de routage d'une structure JSON."""
    if isinstance(value, dict):
        normalized: dict[Any, Any] = {}
        for key, entry in value.items():
            if key in _USER_ROUTING_URL_KEYS and isinstance(entry, str):
                normalized[key] = normalize_routing_url(entry)
            else:
                normalized[key] = normalize_routing_urls(entry)
        return normalized
    if isinstance(value, list):
        return [normalize_routing_urls(entry) for entry in value]
    return value


def _parse_route_metric(raw_leg: dict[str, Any], key: str) -> float:
    """Lit une métrique OSRM (mètres/secondes) en rejetant les valeurs invalides."""
    value = raw_leg.get(key)
    if isinstance(value, bool):
        raise RuntimeError(f"Métrique de routage invalide ({key}).")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"Métrique de routage absente ({key}).") from exc
    if not math.isfinite(number) or number < 0:
        raise RuntimeError(f"Métrique de routage invalide ({key}).")
    return number


def _route_from_osrm(
    points: list[dict[str, Any]],
    mode: TravelMode,
) -> list[dict[str, Any]]:
    global _LAST_REQUEST_AT
    settings = get_settings()
    url = _build_request_url(points, mode)
    directions_url = build_directions_url(points, mode)
    headers = {
        "User-Agent": settings.nominatim_user_agent,
        "Accept": "application/json",
    }
    with _REQUEST_LOCK:
        now = time.monotonic()
        if now < _UNAVAILABLE_UNTIL:
            raise RuntimeError("Service de routage temporairement indisponible.")
        # Petite temporisation pour respecter l'usage raisonnable des instances
        # publiques OSRM, sans bloquer durablement la planification.
        wait = 0.15 - (now - _LAST_REQUEST_AT)
        if wait > 0:
            time.sleep(wait)
        _LAST_REQUEST_AT = time.monotonic()

    response = httpx.get(
        url,
        timeout=settings.routing_timeout_seconds,
        headers=headers,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        raise RuntimeError("Réponse de routage invalide.")
    routes = payload.get("routes") or []
    if not routes or not isinstance(routes[0], dict):
        raise RuntimeError("Aucun itinéraire retourné par le service de routage.")
    raw_legs = routes[0].get("legs") or []
    if not isinstance(raw_legs, list) or len(raw_legs) != len(points) - 1:
        raise RuntimeError("Segments de routage incomplets.")

    legs: list[dict[str, Any]] = []
    retrieved_at = datetime.now(UTC)
    for origin, destination, raw_leg in zip(points, points[1:], raw_legs):
        if not isinstance(raw_leg, dict):
            raise TypeError("Segment de routage invalide.")
        distance_m = _parse_route_metric(raw_leg, "distance")
        duration_s = _parse_route_metric(raw_leg, "duration")
        leg = _base_leg(origin, destination, mode)
        leg.update(
            {
                "retrieved_at": retrieved_at.isoformat(),
                "distance_km": round(distance_m / 1000.0, 3),
                "duration_minutes": round(duration_s / 60.0, 1),
                "is_estimate": False,
                "source": "osrm",
                "source_name": f"OSRM (OpenStreetMap, {mode})",
                "source_url": directions_url,
                "source_api_url": url,
                "status": "ok",
                "note": None,
            }
        )
        legs.append(leg)
    return legs


def route_path(
    points: list[dict[str, Any]],
    mode: str | None = "foot",
) -> list[dict[str, Any]]:
    """Calcule les segments réels entre des points successifs (OSRM).

    Un seul appel OSRM est effectué pour tous les points d'une journée. En cas
    d'échec, chaque segment retourne une estimation haversine explicitement
    marquée comme telle.
    """
    global _UNAVAILABLE_UNTIL
    normalized_mode = normalize_mode(mode)
    cleaned, coordinates_valid = _points_with_coordinates(points)
    if len(cleaned) < 2:
        return []

    if not coordinates_valid:
        return _estimate_legs(
            cleaned,
            normalized_mode,
            reason="Coordonnées GPS manquantes ou invalides.",
            status="unavailable",
        )

    settings = get_settings()
    if not settings.routing_enabled:
        return _estimate_legs(
            cleaned,
            normalized_mode,
            reason="Routage réel désactivé dans la configuration.",
        )

    cache_key = _cache_key(cleaned, normalized_mode)
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _ROUTING_CACHE.get(cache_key)
        if cached and cached[0] > now:
            return deepcopy(cached[1])

    try:
        legs = _route_from_osrm(cleaned, normalized_mode)
    except Exception as exc:  # noqa: BLE001 - le calcul ne doit jamais planter
        logger.warning("Routage OSRM indisponible ({}): {}", normalized_mode, exc)
        with _REQUEST_LOCK:
            _UNAVAILABLE_UNTIL = time.monotonic() + settings.routing_cooldown_seconds
        return _estimate_legs(
            cleaned,
            normalized_mode,
            reason=f"Service de routage indisponible : {exc}",
        )

    now = time.monotonic()
    with _CACHE_LOCK:
        _ROUTING_CACHE[cache_key] = (
            now + settings.routing_cache_ttl_seconds,
            deepcopy(legs),
        )
    return legs


def route_leg(
    origin: dict[str, Any],
    destination: dict[str, Any],
    mode: str | None = "foot",
) -> dict[str, Any]:
    """Calcule un unique trajet entre deux lieux."""
    legs = route_path([origin, destination], mode)
    if legs:
        return legs[0]
    return _base_leg(origin, destination, normalize_mode(mode))
