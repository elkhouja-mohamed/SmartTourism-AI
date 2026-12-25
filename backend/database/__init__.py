"""Couche base de données locale de Smart Tourism AI."""

from backend.database.models import Base, PlaceRecord, TavilySearchCacheRecord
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
from backend.database.search_cache import (
    load_tavily_search_cache,
    save_tavily_search_cache,
)

__all__ = [
    "Base",
    "PlaceRecord",
    "TavilySearchCacheRecord",
    "SaveReport",
    "build_database_url",
    "build_session_factory",
    "count_places",
    "create_engine_for_url",
    "get_engine",
    "get_session_factory",
    "init_db",
    "list_places",
    "load_tavily_search_cache",
    "place_from_record",
    "reset_engine_cache",
    "save_places",
    "save_places_with_session",
    "save_tavily_search_cache",
    "session_scope",
]
