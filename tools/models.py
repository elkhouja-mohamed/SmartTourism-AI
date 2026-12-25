"""Modèles de données pour les sources touristiques."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, computed_field


class GeoPoint(BaseModel):
    """Point géographique géocodé."""

    latitude: float
    longitude: float
    display_name: str | None = None


class Place(BaseModel):
    """Lieu touristique issu d'OpenStreetMap, au format commun.

    Les champs optionnels restent à ``None`` lorsqu'une source ne fournit pas
    l'information : aucun prix, horaire ou disponibilité n'est inventé.
    """

    name: str
    category: str = "place"
    latitude: float
    longitude: float
    description: str | None = None
    city: str | None = None
    administrative_area: str | None = None
    address: str | None = None
    opening_hours: str | None = None
    website: str | None = None
    cuisine: str | None = None
    price: str | None = None
    price_currency: str | None = None
    # Traçabilité et fiabilité du prix lorsqu'une source le fournit ou qu'un
    # connecteur tarifaire officiel l'a vérifié/ajouté.
    price_source: str | None = None
    price_source_name: str | None = None
    price_source_url: str | None = None
    price_retrieved_at: datetime | None = None
    price_reliability: str | None = None
    price_validation_status: str | None = None
    price_evidence: str | None = None
    price_unit: str | None = None
    price_quantity: int | None = None
    availability: str | None = None
    source: str = Field(default="openstreetmap")
    source_name: str | None = None
    source_url: str | None = None
    retrieved_at: datetime | None = None
    osm_type: str | None = None
    osm_id: int | None = None


class ToolSource(BaseModel):
    """Source consultée par un outil de recherche."""

    name: str
    url: str | None = None


class ToolResult(BaseModel):
    """Enveloppe JSON commune retournée par les outils touristiques."""

    tool: str
    destination: str
    retrieved_at: datetime
    status: Literal["ok", "empty", "error"] = "ok"
    results: list[Place] = Field(default_factory=list)
    sources: list[ToolSource] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)

    @computed_field
    @property
    def count(self) -> int:
        """Nombre de résultats réellement disponibles."""
        return len(self.results)

    def as_dict(self) -> dict[str, Any]:
        """Version JSON sérialisable, adaptée à l'API et à LangChain."""
        return self.model_dump(mode="json")
