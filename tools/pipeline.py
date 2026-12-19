"""Pipeline complet : collecte, normalisation, export et stockage local."""

from dataclasses import dataclass
from pathlib import Path

from loguru import logger
from sqlalchemy.orm import Session, sessionmaker

from backend.database.repository import save_places_with_session
from backend.database.session import init_db
from tools.collector import collect_city_dataset
from tools.exporter import export_processed_places, export_raw_places


@dataclass
class CollectionReport:
    """Compte rendu d'une collecte persistée."""

    city: str
    collected: int = 0
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    raw_file: str | None = None
    processed_file: str | None = None

    def as_dict(self) -> dict[str, object]:
        """Version sérialisable du compte rendu."""
        return {
            "city": self.city,
            "collected": self.collected,
            "inserted": self.inserted,
            "updated": self.updated,
            "skipped": self.skipped,
            "raw_file": self.raw_file,
            "processed_file": self.processed_file,
        }


def _init_database(session_factory: sessionmaker[Session] | None) -> None:
    """Crée les tables sur la base liée à la fabrique de sessions fournie."""
    if session_factory is None:
        init_db()
        return
    bind = getattr(session_factory, "kw", {}).get("bind")
    init_db(bind)


def collect_and_store(
    city: str,
    *,
    limit: int = 50,
    radius_meters: int | None = None,
    session_factory: sessionmaker[Session] | None = None,
    export_files: bool = True,
    raw_directory: Path | None = None,
    processed_directory: Path | None = None,
) -> CollectionReport:
    """Collecte les lieux d'une ville, les exporte et les enregistre en base."""
    dataset = collect_city_dataset(
        city,
        limit=limit,
        radius_meters=radius_meters,
    )
    report = CollectionReport(city=dataset.city, collected=len(dataset.places))

    if not dataset.places:
        logger.warning("Aucun lieu collecté pour '{}', rien à enregistrer.", city)
        return report

    _init_database(session_factory)
    save_report = save_places_with_session(
        dataset.places,
        session_factory=session_factory,
    )
    report.inserted = save_report.inserted
    report.updated = save_report.updated
    report.skipped = save_report.skipped

    if export_files:
        if dataset.raw_places:
            report.raw_file = str(
                export_raw_places(
                    dataset.raw_places,
                    dataset.city,
                    directory=raw_directory,
                )
            )
        report.processed_file = str(
            export_processed_places(
                dataset.places,
                dataset.city,
                directory=processed_directory,
            )
        )

    logger.info(
        "Collecte '{}' terminée : {} lieu(x), {} ajouté(s), {} mis à jour.",
        dataset.city,
        report.collected,
        report.inserted,
        report.updated,
    )
    return report
