"""Collecte de données touristiques OpenStreetMap pour une ville.

Le collecteur s'appuie sur :
- Nominatim pour le géocodage de la ville ;
- Overpass API pour les lieux touristiques, attractions et points d'intérêt ;
- Nominatim (recherche bornée) comme source de repli si Overpass échoue ;
- `tools.normalization` pour produire un format commun dédupliqué.
"""

from dataclasses import dataclass

from loguru import logger

from backend.core.config import get_settings
from tools.geocoding import geocode, search_pois_nominatim
from tools.models import Place
from tools.normalization import (
    EXCLUDED_TOURISM_TYPES,
    clean_text,
    filter_places_for_destination,
    normalize_places,
)
from tools.overpass import search_places

# Catégories Overpass collectées pour les points d'intérêt touristiques
COLLECT_CATEGORIES: tuple[str, ...] = ("tourism", "historic", "leisure", "natural")

# Mots-clés utilisés par le repli Nominatim
_NOMINATIM_KEYWORDS = [
    "museum",
    "attraction",
    "monument",
    "garden",
    "park",
    "viewpoint",
    "kasbah",
    "gorges",
]


@dataclass
class CollectedDataset:
    """Résultat d'une collecte : données brutes et données normalisées."""

    city: str
    raw_places: list[Place]
    places: list[Place]


def _collect_from_overpass(
    latitude: float,
    longitude: float,
    radius_meters: int,
    limit: int,
) -> list[Place]:
    """Interroge Overpass par catégorie avec un quota approximatif par famille."""
    raw_places: list[Place] = []
    per_category = max(1, limit // len(COLLECT_CATEGORIES))

    for index, category in enumerate(COLLECT_CATEGORIES):
        remaining = limit - len(raw_places)
        if remaining <= 0:
            break
        # Les dernières catégories peuvent utiliser tout le quota restant
        if index == len(COLLECT_CATEGORIES) - 1:
            quota = remaining
        else:
            quota = min(remaining, max(per_category, 5))
        raw_places.extend(
            search_places(
                latitude,
                longitude,
                category=category,
                radius_meters=radius_meters,
                limit=quota,
            )
        )

    return raw_places


def collect_city_dataset(
    city: str,
    limit: int = 50,
    radius_meters: int | None = None,
) -> CollectedDataset:
    """Collecte les lieux d'une ville et retourne brut + normalisé.

    Retourne un jeu vide si la ville est introuvable ou si aucune source
    n'est disponible. Les exceptions réseau sont absorbées par les clients
    sous-jacents et journalisées.
    """
    city_name = clean_text(city)
    if not city_name:
        raise ValueError("Le nom de la ville ne peut pas être vide.")
    limit = max(1, min(int(limit), 200))

    point = geocode(city_name)
    if point is None:
        logger.warning("Ville introuvable via Nominatim : '{}'", city_name)
        return CollectedDataset(city=city_name, raw_places=[], places=[])

    radius = radius_meters or get_settings().overpass_radius_meters
    logger.info(
        "Collecte pour '{}' (centre {:.4f}, {:.4f}, rayon {} m, limite {})",
        city_name,
        point.latitude,
        point.longitude,
        radius,
        limit,
    )

    raw_places = _collect_from_overpass(
        point.latitude,
        point.longitude,
        radius_meters=radius,
        limit=limit,
    )

    if not raw_places:
        logger.info(
            "Aucun résultat Overpass pour '{}', repli sur la recherche Nominatim",
            city_name,
        )
        raw_places = search_pois_nominatim(
            point.latitude,
            point.longitude,
            keywords=_NOMINATIM_KEYWORDS,
            radius_meters=radius,
            limit=limit,
            allowed_categories={
                "tourism",
                "historic",
                "leisure",
                "natural",
                "waterway",
                "highway",
            },
            excluded_types=EXCLUDED_TOURISM_TYPES,
        )

    raw_places = filter_places_for_destination(
        raw_places,
        city_name,
        latitude=point.latitude,
        longitude=point.longitude,
        radius_meters=radius,
    )
    places = normalize_places(raw_places, city=city_name)
    logger.info(
        "{} lieu(x) normalisé(s) et dédupliqué(s) pour '{}'",
        len(places[:limit]),
        city_name,
    )
    return CollectedDataset(
        city=city_name,
        raw_places=raw_places,
        places=places[:limit],
    )


def collect_city_places(
    city: str,
    limit: int = 50,
    radius_meters: int | None = None,
) -> list[Place]:
    """Collecte et normalise les lieux touristiques d'une ville."""
    return collect_city_dataset(
        city,
        limit=limit,
        radius_meters=radius_meters,
    ).places
