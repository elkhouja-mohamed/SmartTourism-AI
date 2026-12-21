"""Normalisation, validation et déduplication des lieux touristiques.

Le format commun est le modèle Pydantic `Place`. Les champs absents restent à
`None` : aucune information n'est inventée.
"""

import math
import re
import unicodedata
from collections.abc import Iterable, Mapping
from difflib import SequenceMatcher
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


_NON_LATIN_RE = re.compile(
    r"[^\x00-\x7F\u00C0-\u024F\u1E00-\u1EFF\s'’\-–—.,()/&+]"
)
_COUNTRY_NAMES = {
    "maroc",
    "morocco",
    "france",
    "espagne",
    "spain",
    "algerie",
    "algeria",
    "tunisie",
    "tunisia",
    "pays bas",
    "netherlands",
    "allemagne",
    "germany",
    "italie",
    "italy",
    "portugal",
    "belgique",
    "belgium",
    "suisse",
    "switzerland",
    "etats unis",
    "usa",
    "canada",
}
_ADMIN_ADDRESS_PREFIXES = (
    "arrondissement",
    "prefecture",
    "pachalik",
    "province",
    "region",
    "cercle",
    "caidat",
    "commune",
    "departement",
    "department",
    "county",
    "state",
)
_DESTINATION_STOPWORDS = {
    "de",
    "du",
    "des",
    "la",
    "le",
    "les",
    "ville",
    "city",
    "commune",
    "municipalite",
    "municipality",
    "el",
    "al",
    "ait",
    "ben",
}


def strip_non_latin(value: str | None) -> str:
    """Retire les écritures non latines (arabe, tifinagh...) d'un libellé.

    Les noms OSM contiennent souvent le nom latin suivi de ses traductions.
    Pour l'affichage voyageur, on conserve la partie latine ; si le libellé
    n'est composé que d'une autre écriture, il est retourné inchangé.
    """
    cleaned = clean_text(value)
    if not cleaned:
        return ""
    stripped = _NON_LATIN_RE.sub(" ", cleaned)
    stripped = re.sub(r"\s+", " ", stripped).strip(" ,-–—")
    return stripped or cleaned


def simplify_address(
    address: str | None,
    *,
    city: str | None = None,
    place_name: str | None = None,
    address_details: Mapping[str, Any] | None = None,
) -> str | None:
    """Produit une adresse courte et lisible à partir d'une adresse OSM.

    Les longs ``display_name`` Nominatim contiennent la hiérarchie
    administrative complète et plusieurs écritures. On ne conserve que la rue
    ou le quartier utile, suivi de la ville. Les adresses déjà courtes sont
    laissées intactes.
    """
    if address_details:
        parts: list[str] = []
        road = (
            address_details.get("road")
            or address_details.get("pedestrian")
            or address_details.get("footway")
            or address_details.get("path")
            or address_details.get("square")
        )
        if road:
            house_number = clean_text(address_details.get("house_number"))
            road_text = strip_non_latin(str(road))
            parts.append(
                f"{house_number} {road_text}".strip() if house_number else road_text
            )
        explicit_city = strip_non_latin(str(city)) if city else ""
        detail_city_raw = (
            address_details.get("city")
            or address_details.get("town")
            or address_details.get("village")
            or address_details.get("municipality")
        )
        detail_city = (
            strip_non_latin(str(detail_city_raw)) if detail_city_raw else ""
        )
        city_display = explicit_city or detail_city
        locality_candidates = [
            address_details.get(key)
            for key in (
                "neighbourhood",
                "suburb",
                "quarter",
                "residential",
                "city_district",
                "village",
                "hamlet",
            )
        ]
        if detail_city and detail_city != city_display:
            locality_candidates.append(detail_city_raw)
        for candidate in locality_candidates:
            candidate_text = strip_non_latin(str(candidate)) if candidate else ""
            if candidate_text and candidate_text not in parts:
                parts.append(candidate_text)
        if city_display and city_display not in parts:
            parts.append(city_display)
        if parts:
            return ", ".join(dict.fromkeys(parts))

    cleaned = clean_text(address)
    if not cleaned:
        return None
    raw_parts = [part.strip() for part in cleaned.split(",") if part.strip()]
    if len(raw_parts) <= 2:
        return ", ".join(raw_parts)

    place_key = normalize_name_key(place_name)
    city_key = normalize_name_key(city)
    city_part: str | None = None
    locality_parts: list[str] = []
    for raw_part in raw_parts:
        part = strip_non_latin(raw_part) or raw_part
        key = normalize_name_key(part)
        if not key or key in _COUNTRY_NAMES:
            continue
        if place_key and key == place_key:
            continue
        if re.fullmatch(r"\d{4,6}", key):
            continue
        if any(
            key == prefix or key.startswith(f"{prefix} ")
            for prefix in _ADMIN_ADDRESS_PREFIXES
        ):
            continue
        if city_key and (key == city_key or city_key in key):
            city_part = city_part or part
            continue
        if part not in locality_parts:
            locality_parts.append(part)

    if city_part:
        if locality_parts:
            return f"{locality_parts[0]}, {city_part}"
        return city_part
    if locality_parts:
        return ", ".join(locality_parts[:2])
    return None


def haversine_distance_meters(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """Distance orthodromique en mètres entre deux points GPS."""
    radius = 6_371_000.0
    lat_a = math.radians(float(latitude_a))
    lat_b = math.radians(float(latitude_b))
    delta_lat = lat_b - lat_a
    delta_lon = math.radians(float(longitude_b) - float(longitude_a))
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * radius * math.asin(min(1.0, math.sqrt(haversine)))


def _consonant_skeleton(token: str) -> str:
    return re.sub(r"[aeiouy]+", "", token)


def _token_matches_destination(token: str, haystack: str, haystack_tokens: set[str]) -> bool:
    if token in haystack_tokens or token in haystack:
        return True
    if len(token) < 5:
        return False
    skeleton = _consonant_skeleton(token)
    for candidate in haystack_tokens:
        if len(candidate) < 4:
            continue
        if skeleton and skeleton == _consonant_skeleton(candidate):
            return True
        if SequenceMatcher(None, token, candidate).ratio() >= 0.78:
            return True
    return False


def destination_matches_text(destination: str | None, text: str | None) -> bool:
    """Vérifie qu'un texte (adresse, ville) correspond à la destination demandée.

    La comparaison ignore la casse, les accents, la ponctuation et tolère les
    variantes de translittération courantes (Boumalne / Boulmane par exemple).
    """
    destination_key = normalize_name_key(destination)
    if not destination_key:
        return True
    text_key = normalize_name_key(text)
    if not text_key:
        return False
    tokens = [
        token
        for token in destination_key.split()
        if token not in _DESTINATION_STOPWORDS
    ]
    if not tokens:
        tokens = destination_key.split()
    haystack_tokens = set(text_key.split())
    return all(
        _token_matches_destination(token, text_key, haystack_tokens)
        for token in tokens
    )


def filter_places_for_destination(
    places: Iterable[Place],
    destination: str | None,
    *,
    latitude: float,
    longitude: float,
    radius_meters: float,
    base_radius_meters: float | None = None,
) -> list[Place]:
    """Ne conserve que les lieux réellement situés dans la zone demandée.

    - rejette tout lieu au-delà du rayon ;
    - au-delà du rayon de base (recherche élargie), exige que l'adresse ou la
      ville mentionne la destination pour éviter toute contamination par une
      ville voisine.
    """
    kept: list[Place] = []
    reference_radius = base_radius_meters or radius_meters
    for place in places:
        if not coordinates_are_valid(place.latitude, place.longitude):
            continue
        distance = haversine_distance_meters(
            latitude,
            longitude,
            place.latitude,
            place.longitude,
        )
        if distance > radius_meters:
            continue
        if distance > reference_radius:
            haystack = " ".join(
                part
                for part in (
                    place.city,
                    place.administrative_area,
                    place.address,
                    place.name,
                )
                if part
            )
            if not destination_matches_text(destination, haystack):
                continue
        kept.append(place)
    return kept


def align_place_with_destination(place: Place, destination: str | None) -> Place:
    """Rend le lieu lisible et cohérent avec la destination demandée.

    Les quartiers ou villages (Mechouar Kasbah, Ait Ouglif...) restent visibles
    dans l'adresse simplifiée, tandis que le champ ville porte la destination
    recherchée pour que l'affichage et les contrôles de cohérence concordent.
    """
    destination_text = strip_non_latin(str(destination)) if destination else ""
    if not destination_text:
        return place
    updates: dict[str, Any] = {}
    existing_city = clean_text(place.city)
    if existing_city and normalize_name_key(existing_city) != normalize_name_key(
        destination_text
    ):
        updates["city"] = destination_text
    elif not existing_city:
        updates["city"] = destination_text
    address = clean_text(place.address)
    if address and not destination_matches_text(destination_text, address):
        updates["address"] = f"{address}, {destination_text}"
    return place.model_copy(update=updates) if updates else place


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

    city_value = _optional(place.city) or clean_text(city)
    if city_value:
        city_value = strip_non_latin(city_value) or city_value

    return place.model_copy(
        update={
            "name": name,
            "description": _optional(place.description),
            "city": city_value,
            "administrative_area": _optional(place.administrative_area),
            "category": _optional(place.category) or "place",
            "address": simplify_address(
                place.address,
                city=city_value,
                place_name=name,
            ),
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
        "administrative_area",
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
