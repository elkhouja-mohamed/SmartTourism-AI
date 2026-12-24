"""Tests de la configuration Alembic et de la migration initiale."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from backend.core.config import get_settings
from backend.database.models import Base

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_alembic_initial_migration_matches_models(monkeypatch, tmp_path):
    database_url = f"sqlite:///{tmp_path / 'alembic.sqlite'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()

    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "head")

    engine = create_engine(database_url, future=True)
    try:
        tables = set(inspect(engine).get_table_names())
        assert tables == set(Base.metadata.tables) | {"alembic_version"}
        # Aucun écart entre les modèles SQLAlchemy et le schéma migré.
        command.check(config)
        command.downgrade(config, "base")
        remaining = set(inspect(engine).get_table_names())
        assert remaining <= {"alembic_version"}
    finally:
        engine.dispose()
