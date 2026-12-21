"""Export JSON des données collectées (brutes et normalisées)."""

import json
import re
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

from backend.core.config import PROJECT_ROOT
from tools.models import Place

RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"


def slugify(value: str) -> str:
    """Transforme un nom de ville en nom de fichier sûr."""
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "ville"


def _timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _write_payload(
    payload: dict,
    path: Path,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def export_raw_places(
    places: list[Place],
    city: str,
    directory: Path | None = None,
) -> Path:
    """Écrit un instantané horodaté des lieux bruts collectés."""
    target_dir = directory or RAW_DATA_DIR
    path = target_dir / f"{slugify(city)}_{_timestamp()}.json"
    payload = {
        "city": city,
        "generated_at": datetime.now(UTC).isoformat(),
        "count": len(places),
        "places": [place.model_dump(mode="json") for place in places],
    }
    return _write_payload(payload, path)


def export_processed_places(
    places: list[Place],
    city: str,
    directory: Path | None = None,
) -> Path:
    """Écrit les lieux normalisés et dédupliqués (fichier stable par ville)."""
    target_dir = directory or PROCESSED_DATA_DIR
    path = target_dir / f"{slugify(city)}.json"
    payload = {
        "city": city,
        "generated_at": datetime.now(UTC).isoformat(),
        "count": len(places),
        "places": [place.model_dump(mode="json") for place in places],
    }
    return _write_payload(payload, path)
