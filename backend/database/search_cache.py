"""Cache PostgreSQL persistant des réponses Tavily."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from backend.database.models import TavilySearchCacheRecord
from backend.database.session import session_scope


def load_tavily_search_cache(
    cache_key: str,
    *,
    max_age_seconds: int,
    session_factory: sessionmaker[Session] | None = None,
) -> dict[str, Any] | None:
    """Retourne une réponse non expirée ou `None` si absente/périmée."""
    if max_age_seconds <= 0:
        return None

    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(
        seconds=max_age_seconds
    )
    with session_scope(session_factory) as session:
        record = session.get(TavilySearchCacheRecord, cache_key)
        if record is None or record.cached_at < cutoff:
            return None
        return deepcopy(record.payload)


def save_tavily_search_cache(
    cache_key: str,
    payload: dict[str, Any],
    *,
    max_age_seconds: int,
    session_factory: sessionmaker[Session] | None = None,
) -> None:
    """Insère ou remplace une réponse, et purge les entrées expirées."""
    if max_age_seconds <= 0:
        return

    now = datetime.now(UTC).replace(tzinfo=None)
    cutoff = now - timedelta(seconds=max_age_seconds)
    with session_scope(session_factory) as session:
        session.execute(
            delete(TavilySearchCacheRecord).where(
                TavilySearchCacheRecord.cached_at < cutoff
            )
        )
        record = session.get(TavilySearchCacheRecord, cache_key)
        if record is None:
            session.add(
                TavilySearchCacheRecord(
                    cache_key=cache_key,
                    payload=deepcopy(payload),
                    cached_at=now,
                )
            )
        else:
            record.payload = deepcopy(payload)
            record.cached_at = now
