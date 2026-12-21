"""Normalisation, validation et déduplication des lieux touristiques.

Le format commun est le modèle Pydantic `Place`. Les champs absents restent à
`None` : aucune information n'est inventée.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import quote_plus

from tools.models import Place

# Types OSM à exclure d'une recherche de lieux touristiques (hébergements...)
EXCLUDED_TOURISM_TYPES = {
    "hotel",
    "guest_house",
    "hostel",
    "motel",
    "apartment",
    "camp_site",
    "caravan_site",
    "chalet",
    "alpine_hut",
    "information",
}

# Balises OSM contenant un prix explicitement renseigné.
_PRICE_TAGS = (
    "charge",
    "price",
    "ticket",
    "admission",
    "entrance",
    "fee:amount",
)

# Balises OSM contenant une devise explicitement renseignée.
_CURRENCY_TAGS = ("charge:currency", "price:currency", "currency")

# Balises OSM contenant une information de disponibilité explicite.
_AVAILABILITY_TAGS = ("availability", "available")

# Valeurs génériques considérées comme des informations manquantes
_PLACEHOLDER_VALUES = {
    "",
    "-",
    "--",
    "?",
    "n/a",
    "na",
    "none",
    "null",
    "inconnu",
    "inconnue",
    "unknown",
    "non renseigné",
    "non renseigne",
}


def clean_text(value: str | None) -> str | None:
    """Nettoie une chaîne et retourne None si elle est vide ou générique."""
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    if text.lower() in _PLACEHOLDER_VALUES:
        return None
    return text


def build_osm_url(osm_type: str | None, osm_id: int | None) -> str | None:
    """Construit l'URL OpenStreetMap de l'objet source, si elle est connue."""
    object_type = (osm_type or "").strip().lower()
    if object_type not in {"node", "way", "relation"} or osm_id is None:
        return None
    try:
        object_id = int(osm_id)
    except (TypeError, ValueError):
        return None
    if object_id <= 0:
        return None
    return f"https://www.openstreetmap.org/{object_type}/{object_id}"


def build_osm_search_url(name: str, city: str | None = None) -> str:
    """Construit une URL de recherche OpenStreetMap consultable."""
    query = " ".join(part for part in (name.strip(), (city or "").strip()) if part)
    return f"https://www.openstreetmap.org/search?query={quote_plus(query)}"


def extract_price(tags: Mapping[str, Any] | None) -> tuple[str | None, str | None]:
    """Extrait un prix et sa devise depuis des balises OSM.

    Seules les valeurs explicitement présentes sont retournées. ``fee=yes``
    indique que le lieu est payant mais ne permet pas de connaître le montant :
    dans ce cas, le prix reste ``None``. ``fee=no`` est une information
    explicite de gratuité et est restitué sous la forme ``Gratuit``.
    """
    if not tags:
        return None, None

    price: str | None = None
    for key in _PRICE_TAGS:
        candidate = clean_text(tags.get(key))
        if candidate and candidate.lower() not in {"yes", "no", "true", "false", "free"}:
            price = candidate
            break

    if price is None:
        fee = clean_text(tags.get("fee"))
        if fee and fee.lower() in {"no", "false", "0", "non"}:
            price = "Gratuit"

    currency = None
    for key in _CURRENCY_TAGS:
        currency = clean_text(tags.get(key))
        if currency:
            currency = currency.upper()
            break

    return price, currency


def extract_availability(tags: Mapping[str, Any] | None) -> str | None:
    """Retourne une disponibilité uniquement si la source l'indique clairement."""
    if not tags:
        return None
    for key in _AVAILABILITY_TAGS:
        value = clean_text(tags.get(key))
        if value:
            return value
    return None


def normalize_name_key(value: str | None) -> str:
    """Clé de comparaison insensible à la casse, aux accents et ponctuation."""
    text = clean_text(value) or ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def coordinates_are_valid(latitude: float | None, longitude: float | None) -> bool:
    """Vérifie que des coordonnées GPS sont exploitables."""
    if latitude is None or longitude is None:
        return False
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0


def normalize_place(place: Place, city: str | None = None) -> Place | None:
    """Retourne une copie normalisée du lieu ou None s'il est inexploitable."""
    name = clean_text(place.name)
    if not name:
        return None
    if not coordinates_are_valid(place.latitude, place.longitude):
        return None

    def _optional(value: str | None) -> str | None:
        return clean_text(value)

    osm_type = _optional(place.osm_type)
    if osm_type is not None:
        osm_type = osm_type.lower()

    return place.model_copy(
        update={
            "name": name,
            "description": _optional(place.description),
            "city": _optional(place.city) or clean_text(city),
            "category": _optional(place.category) or "place",
            "address": _optional(place.address),
            "opening_hours": _optional(place.opening_hours),
            "website": _optional(place.website),
            "cuisine": _optional(place.cuisine),
            "price": _optional(place.price),
            "price_currency": _optional(place.price_currency),
            "availability": _optional(place.availability),
            "source": _optional(place.source) or "openstreetmap",
            "source_name": _optional(place.source_name),
            "source_url": _optional(place.source_url),
            "retrieved_at": place.retrieved_at,
            "osm_type": osm_type,
            "latitude": float(place.latitude),
            "longitude": float(place.longitude),
        }
    )


def _merge_missing(primary: Place, duplicate: Place) -> Place:
    """Complète les champs manquants du premier lieu avec le doublon."""
    updates: dict[str, object] = {}
    optional_fields = (
        "description",
        "address",
        "opening_hours",
        "website",
        "cuisine",
        "price",
        "price_currency",
        "availability",
        "source_name",
        "source_url",
        "retrieved_at",
        "city",
        "osm_type",
        "osm_id",
    )
    for field in optional_fields:
        if getattr(primary, field) in (None, "") and getattr(duplicate, field) not in (
            None,
            "",
        ):
            updates[field] = getattr(duplicate, field)
    return primary.model_copy(update=updates) if updates else primary


def _place_identity_keys(place: Place) -> list[str]:
    keys: list[str] = []
    if place.osm_type and place.osm_id is not None:
        keys.append(f"osm:{place.osm_type}:{place.osm_id}")
    name_key = normalize_name_key(place.name)
    if name_key:
        keys.append(
            "name:"
            f"{name_key}|{(place.city or '').lower()}|"
            f"{round(place.latitude, 3)}|{round(place.longitude, 3)}"
        )
    return keys


def deduplicate_places(places: Iterable[Place]) -> list[Place]:
    """Supprime les doublons (identité OSM ou nom + ville + position proche)."""
    result: list[Place] = []
    index_by_key: dict[str, int] = {}

    for place in places:
        keys = _place_identity_keys(place)
        existing_index = next(
            (index_by_key[key] for key in keys if key in index_by_key), None
        )
        if existing_index is not None:
            result[existing_index] = _merge_missing(result[existing_index], place)
            for key in keys:
                index_by_key.setdefault(key, existing_index)
            continue

        new_index = len(result)
        result.append(place)
        for key in keys:
            index_by_key[key] = new_index

    return result


def normalize_places(
    places: Iterable[Place],
    city: str | None = None,
) -> list[Place]:
    """Normalise puis déduplique une liste de lieux."""
    normalized: list[Place] = []
    for place in places:
        normalized_place = normalize_place(place, city=city)
        if normalized_place is not None:
            normalized.append(normalized_place)
    return deduplicate_places(normalized)


def place_dedupe_key(place: Place) -> str:
    """Clé unique stable utilisée pour la base de données locale."""
    if place.osm_type and place.osm_id is not None:
        return f"osm:{place.osm_type}:{place.osm_id}"
    return (
        f"name:{normalize_name_key(place.name)}|"
        f"{(place.city or '').strip().lower()}|"
        f"{round(place.latitude, 3)}|{round(place.longitude, 3)}"
    )
