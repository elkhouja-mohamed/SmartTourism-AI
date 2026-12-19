"""Couche base de données locale de Smart Tourism AI."""

from backend.database.models import Base, PlaceRecord
from backend.database.repository import (
    SaveReport,
    count_places,
    list_places,
    place_from_record,
    save_places,
    save_places_with_session,
)
from backend.database.session import (
    build_database_url,
    build_session_factory,
    create_engine_for_url,
    get_engine,
    get_session_factory,
    init_db,
    reset_engine_cache,
    session_scope,
)

__all__ = [
    "Base",
    "PlaceRecord",
    "SaveReport",
    "build_database_url",
    "build_session_factory",
    "count_places",
    "create_engine_for_url",
    "get_engine",
    "get_session_factory",
    "init_db",
    "list_places",
    "place_from_record",
    "reset_engine_cache",
    "save_places",
    "save_places_with_session",
    "session_scope",
]
