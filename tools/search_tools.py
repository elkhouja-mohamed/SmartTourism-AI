"""Outils publics de recherche touristique exposés à l'agent.

Chaque outil retourne un `ToolResult` JSON commun contenant les résultats, les
sources consultées, la date de récupération et les éventuelles erreurs.
Aucune information absente (prix, horaires, disponibilité) n'est inventée.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from tools.geocoding import geocode
from tools.models import Place, ToolResult, ToolSource
from tools.normalization import build_osm_search_url, build_osm_url
from tools.tourism import (
    find_accommodations,
    find_activities,
    find_restaurants,
    find_tourism_places,
)

_MAX_RESULTS = 20
_MIN_RADIUS_METERS = 100
_MAX_RADIUS_METERS = 50_000

SearchStatus = Literal["ok", "empty", "error"]


def _normalize_limit(limit: int) -> int:
    return max(1, min(int(limit), _MAX_RESULTS))


def _validate_radius(radius_meters: int | None) -> str | None:
    """Retourne un message d'erreur si le rayon demandé est invalide."""
    if radius_meters is None:
        return None
    try:
        radius = int(radius_meters)
    except (TypeError, ValueError):
        return "Le rayon de recherche doit être un nombre entier de mètres."
    if radius < _MIN_RADIUS_METERS or radius > _MAX_RADIUS_METERS:
        return (
            "Le rayon de recherche doit être compris entre "
            f"{_MIN_RADIUS_METERS} et {_MAX_RADIUS_METERS} mètres."
        )
    return None


def _build_result(
    tool: str,
    destination: str,
    places: list[Place],
    *,
    status: SearchStatus = "ok",
    errors: list[str] | None = None,
) -> ToolResult:
    """Enrichit les résultats et construit l'enveloppe commune."""
    retrieved_at = datetime.now(UTC)
    enriched: list[Place] = []
    for place in places:
        updates: dict[str, Any] = {}
        if place.retrieved_at is None:
            updates["retrieved_at"] = retrieved_at
        if not place.source_url:
            candidate_url = build_osm_url(place.osm_type, place.osm_id)
            updates["source_url"] = candidate_url or build_osm_search_url(
                place.name,
                place.city or destination,
            )
        if not place.source_name:
            updates["source_name"] = place.source or "OpenStreetMap"
        if place.price is not None and str(place.price).strip() != "":
            source_url = updates.get("source_url", place.source_url)
            source_name = updates.get("source_name", place.source_name)
            if not place.price_source_url and source_url:
                updates["price_source_url"] = source_url
            if not place.price_source_name and source_name:
                updates["price_source_name"] = source_name
            if not place.price_retrieved_at:
                updates["price_retrieved_at"] = retrieved_at
            if not place.price_source:
                updates["price_source"] = "source_declared"
            if not place.price_reliability:
                updates["price_reliability"] = (
                    "open_data"
                    if "openstreetmap.org" in str(source_url or "")
                    else "declared"
                )
        enriched.append(place.model_copy(update=updates) if updates else place)

    sources: list[ToolSource] = []
    seen_sources: set[tuple[str, str | None]] = set()
    for place in enriched:
        source_name = place.source_name or place.source or "OpenStreetMap"
        key = (source_name, place.source_url)
        if key not in seen_sources:
            seen_sources.add(key)
            sources.append(ToolSource(name=source_name, url=place.source_url))

    return ToolResult(
        tool=tool,
        destination=destination,
        retrieved_at=retrieved_at,
        status=status,
        results=enriched,
        sources=sources,
        errors=errors or [],
    )


def _run_search(
    tool: str,
    destination: str,
    finder: Callable[..., list[Place]],
    *,
    limit: int,
    radius_meters: int | None,
    finder_kwargs: dict[str, Any] | None = None,
) -> ToolResult:
    """Exécute une recherche avec validation, géocodage et gestion d'erreurs."""
    cleaned_destination = (destination or "").strip()
    if not cleaned_destination:
        return _build_result(
            tool,
            cleaned_destination,
            [],
            status="error",
            errors=["Le nom de la destination est obligatoire."],
        )

    radius_error = _validate_radius(radius_meters)
    if radius_error:
        return _build_result(
            tool,
            cleaned_destination,
            [],
            status="error",
            errors=[radius_error],
        )

    try:
        normalized_limit = _normalize_limit(limit)
    except (TypeError, ValueError):
        return _build_result(
            tool,
            cleaned_destination,
            [],
            status="error",
            errors=["Le nombre maximum de résultats doit être un entier."],
        )

    try:
        point = geocode(cleaned_destination)
    except Exception as exc:  # noqa: BLE001 - l'outil ne doit jamais planter
        return _build_result(
            tool,
            cleaned_destination,
            [],
            status="error",
            errors=[f"Géocodage indisponible pour {cleaned_destination} : {exc}"],
        )
    if point is None:
        return _build_result(
            tool,
            cleaned_destination,
            [],
            status="error",
            errors=[
                (
                    "Destination introuvable ou service de géocodage "
                    "temporairement indisponible via Nominatim : "
                    f"{cleaned_destination}."
                )
            ],
        )

    try:
        places = finder(
            cleaned_destination,
            radius_meters=radius_meters,
            limit=normalized_limit,
            point=point,
            **(finder_kwargs or {}),
        )
    except Exception as exc:  # noqa: BLE001 - l'outil ne doit jamais planter
        return _build_result(
            tool,
            cleaned_destination,
            [],
            status="error",
            errors=[f"Recherche touristique indisponible : {exc}"],
        )
    if not places:
        return _build_result(
            tool,
            cleaned_destination,
            [],
            status="empty",
            errors=[
                "Aucun résultat disponible dans OpenStreetMap pour cette recherche."
            ],
        )
    return _build_result(tool, cleaned_destination, places)


def search_tourist_places(
    destination: str,
    *,
    limit: int = 8,
    radius_meters: int | None = None,
) -> ToolResult:
    """Recherche monuments, musées, sites historiques et attractions."""
    return _run_search(
        "search_tourist_places",
        destination,
        find_tourism_places,
        limit=limit,
        radius_meters=radius_meters,
    )


def search_restaurants(
    destination: str,
    *,
    cuisine: str | None = None,
    limit: int = 8,
    radius_meters: int | None = None,
) -> ToolResult:
    """Recherche des restaurants, cafés et lieux de restauration.

    Le filtre `cuisine` s'appuie uniquement sur la valeur OSM lorsqu'elle est
    renseignée.
    """
    return _run_search(
        "search_restaurants",
        destination,
        find_restaurants,
        limit=limit,
        radius_meters=radius_meters,
        finder_kwargs={"cuisine": cuisine},
    )


def search_accommodations(
    destination: str,
    *,
    limit: int = 8,
    radius_meters: int | None = None,
) -> ToolResult:
    """Recherche hôtels, auberges, campings et autres hébergements.

    OpenStreetMap ne fournit généralement ni prix temps réel ni disponibilité :
    ces champs restent `None` lorsqu'ils ne sont pas explicitement présents.
    """
    return _run_search(
        "search_accommodations",
        destination,
        find_accommodations,
        limit=limit,
        radius_meters=radius_meters,
    )


def search_activities(
    destination: str,
    *,
    interests: list[str] | None = None,
    limit: int = 8,
    radius_meters: int | None = None,
) -> ToolResult:
    """Recherche des activités culturelles, sportives et de loisirs.

    `interests` sert à prioriser les résultats dont le nom, la catégorie ou la
    description correspondent aux préférences de l'utilisateur.
    """
    return _run_search(
        "search_activities",
        destination,
        find_activities,
        limit=limit,
        radius_meters=radius_meters,
        finder_kwargs={"interests": interests},
    )
