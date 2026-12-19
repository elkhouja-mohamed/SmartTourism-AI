"""Dépôt de persistance des lieux touristiques normalisés."""

from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.database.models import PlaceRecord
from backend.database.session import session_scope
from tools.models import Place
from tools.normalization import (
    deduplicate_places,
    normalize_places,
    place_dedupe_key,
)

# Champs simples recopiés tels quels dans la base
_TEXT_FIELDS = (
    "name",
    "category",
    "description",
    "city",
    "address",
    "opening_hours",
    "website",
    "cuisine",
    "source",
    "osm_type",
    "osm_id",
)


@dataclass
class SaveReport:
    """Résultat d'une opération d'enregistrement."""

    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    total: int = 0
    records: list[PlaceRecord] = field(default_factory=list)

    def as_dict(self) -> dict[str, int]:
        """Version sérialisable du rapport."""
        return {
            "inserted": self.inserted,
            "updated": self.updated,
            "skipped": self.skipped,
            "total": self.total,
        }


def _apply_place(record: PlaceRecord, place: Place) -> bool:
    """Recopie les valeurs non nulles du lieu et indique si un champ a changé."""
    changed = False
    values = place.model_dump()
    for field_name in _TEXT_FIELDS:
        value = values.get(field_name)
        if value is None:
            # Ne jamais écraser une information existante par une absence.
            continue
        if getattr(record, field_name) != value:
            setattr(record, field_name, value)
            changed = True

    for field_name in ("latitude", "longitude"):
        value = values.get(field_name)
        if value is not None and getattr(record, field_name) != value:
            setattr(record, field_name, value)
            changed = True
    return changed


def save_places(session: Session, places: Iterable[Place]) -> SaveReport:
    """Insère ou met à jour une liste de lieux, sans commit.

    Les doublons internes à la liste sont fusionnés avant l'écriture. Un lieu
    déjà présent est mis à jour uniquement avec les informations disponibles :
    une valeur absente (`None`) ne remplace jamais une donnée existante.
    """
    normalized = normalize_places(list(places))
    unique_places = deduplicate_places(normalized)
    report = SaveReport(total=len(unique_places))
    if not unique_places:
        return report

    keys = [place_dedupe_key(place) for place in unique_places]
    existing_records = session.scalars(
        select(PlaceRecord).where(PlaceRecord.dedupe_key.in_(keys))
    ).all()
    records_by_key = {record.dedupe_key: record for record in existing_records}

    for place, key in zip(unique_places, keys, strict=True):
        record = records_by_key.get(key)
        if record is None:
            record = PlaceRecord(dedupe_key=key)
            _apply_place(record, place)
            session.add(record)
            records_by_key[key] = record
            report.inserted += 1
            report.records.append(record)
            continue

        if _apply_place(record, place):
            report.updated += 1
        report.records.append(record)

    session.flush()
    return report


def save_places_with_session(
    places: Iterable[Place],
    session_factory: sessionmaker[Session] | None = None,
) -> SaveReport:
    """Enregistre les lieux dans une transaction dédiée."""
    with session_scope(session_factory) as session:
        return save_places(session, places)


def list_places(
    session: Session,
    *,
    city: str | None = None,
    category: str | None = None,
    limit: int | None = None,
) -> list[PlaceRecord]:
    """Liste les lieux enregistrés, avec filtres facultatifs."""
    statement = select(PlaceRecord).order_by(PlaceRecord.name)
    if city:
        statement = statement.where(PlaceRecord.city == city)
    if category:
        statement = statement.where(PlaceRecord.category == category)
    if limit is not None:
        statement = statement.limit(max(0, int(limit)))
    return list(session.scalars(statement).all())


def count_places(
    session: Session,
    *,
    city: str | None = None,
) -> int:
    """Compte les lieux enregistrés (éventuellement pour une ville)."""
    statement = select(func.count()).select_from(PlaceRecord)
    if city:
        statement = statement.where(PlaceRecord.city == city)
    return int(session.scalar(statement) or 0)


def place_from_record(record: PlaceRecord) -> Place:
    """Convertit un enregistrement SQLAlchemy en modèle `Place`."""
    return Place(
        name=record.name,
        category=record.category,
        latitude=record.latitude,
        longitude=record.longitude,
        description=record.description,
        city=record.city,
        address=record.address,
        opening_hours=record.opening_hours,
        website=record.website,
        cuisine=record.cuisine,
        source=record.source,
        osm_type=record.osm_type,
        osm_id=record.osm_id,
    )
