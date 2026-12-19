"""Modèles de données pour les sources touristiques."""

from pydantic import BaseModel, Field


class GeoPoint(BaseModel):
    """Point géographique géocodé."""

    latitude: float
    longitude: float
    display_name: str | None = None


class Place(BaseModel):
    """Lieu touristique issu d'OpenStreetMap, au format commun."""

    name: str
    category: str = "place"
    latitude: float
    longitude: float
    description: str | None = None
    city: str | None = None
    address: str | None = None
    opening_hours: str | None = None
    website: str | None = None
    cuisine: str | None = None
    source: str = Field(default="openstreetmap")
    osm_type: str | None = None
    osm_id: int | None = None
