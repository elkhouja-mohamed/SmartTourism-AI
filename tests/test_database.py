"""Tests de la couche base de données locale (SQLite en mémoire)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.engine import make_url

from backend.core.config import Settings
from backend.database.models import TavilySearchCacheRecord
from backend.database.repository import (
    count_places,
    list_places,
    place_from_record,
    save_places,
)
from backend.database.session import (
    build_database_url,
    build_session_factory,
    create_engine_for_url,
    init_db,
    session_scope,
)
from backend.database.search_cache import (
    load_tavily_search_cache,
    save_tavily_search_cache,
)
from tools.models import Place


@pytest.fixture
def session_factory():
    engine = create_engine_for_url("sqlite+pysqlite:///:memory:")
    init_db(engine)
    return build_session_factory(engine=engine)


def _place(**overrides) -> Place:
    data = {
        "name": "Jardin Majorelle",
        "category": "attraction",
        "latitude": 31.6417,
        "longitude": -8.0031,
        "city": "Marrakech",
    }
    data.update(overrides)
    return Place(**data)


def test_build_database_url_rebuilds_url_with_unencoded_password():
    settings = Settings(
        database_url="postgresql+psycopg://user:pass@word@localhost:5432/smart",
        db_host="localhost",
        db_port=5432,
        db_name="smart_tourism",
        db_user="smart_user",
        db_password="pass@word",
    )

    url = make_url(build_database_url(settings))

    assert url.host == "localhost"
    assert url.database == "smart_tourism"
    assert url.username == "smart_user"
    assert url.password == "pass@word"


def test_build_database_url_keeps_valid_urls():
    valid = "postgresql+psycopg://user:secret@dbhost:5432/mydb"
    sqlite = "sqlite+pysqlite:///:memory:"

    assert build_database_url(Settings(database_url=valid)) == valid
    assert build_database_url(Settings(database_url=sqlite)) == sqlite


def test_build_database_url_uses_components_without_database_url():
    settings = Settings(
        database_url="",
        db_host="db.local",
        db_port=5433,
        db_name="tourisme",
        db_user="demo",
        db_password="secret",
    )

    url = make_url(build_database_url(settings))

    assert url.host == "db.local"
    assert url.port == 5433
    assert url.database == "tourisme"


def test_save_places_inserts_and_lists(session_factory):
    places = [
        _place(name="Jardin Majorelle"),
        _place(
            name="Koutoubia",
            category="monument",
            latitude=31.6238,
            longitude=-7.9933,
            description=None,
        ),
    ]

    with session_scope(session_factory) as session:
        report = save_places(session, places)
        assert report.inserted == 2
        assert report.updated == 0
        assert report.total == 2
        assert count_places(session) == 2

        records = list_places(session)
        assert [record.name for record in records] == ["Jardin Majorelle", "Koutoubia"]
        assert records[0].city == "Marrakech"
        assert records[1].description is None


def test_save_places_updates_existing_without_duplicating(session_factory):
    original = _place(osm_type="node", osm_id=10, website=None)
    enriched = _place(
        osm_type="node",
        osm_id=10,
        website="https://example.org",
        description="Jardin botanique",
    )

    with session_scope(session_factory) as session:
        first = save_places(session, [original])
        assert first.inserted == 1

        second = save_places(session, [enriched])
        assert second.inserted == 0
        assert second.updated == 1
        assert count_places(session) == 1

        record = list_places(session)[0]
        assert record.website == "https://example.org"
        assert record.description == "Jardin botanique"


def test_save_places_never_erases_existing_information(session_factory):
    original = _place(website="https://example.org", opening_hours="9-18")

    with session_scope(session_factory) as session:
        save_places(session, [original])
        report = save_places(
            session,
            [_place(website=None, opening_hours=None)],
        )

        record = list_places(session)[0]
        assert report.updated == 0
        assert record.website == "https://example.org"
        assert record.opening_hours == "9-18"


def test_save_places_merges_duplicates_before_insert(session_factory):
    duplicate_without_site = _place(osm_type="node", osm_id=5)
    duplicate_with_site = _place(
        osm_type="node",
        osm_id=5,
        website="https://example.org",
    )

    with session_scope(session_factory) as session:
        report = save_places(session, [duplicate_without_site, duplicate_with_site])

        assert report.inserted == 1
        assert count_places(session) == 1
        assert list_places(session)[0].website == "https://example.org"


def test_save_places_skips_invalid_places(session_factory):
    with session_scope(session_factory) as session:
        report = save_places(
            session,
            [
                _place(name="   "),
                _place(name="Coordonnées invalides", latitude=200),
            ],
        )

        assert report.inserted == 0
        assert report.total == 0
        assert count_places(session) == 0


def test_list_places_filters_and_limits(session_factory):
    with session_scope(session_factory) as session:
        save_places(
            session,
            [
                _place(name="A", category="museum"),
                _place(name="B", category="museum"),
                _place(name="C", category="park", city="Rabat"),
            ],
        )

        assert [record.name for record in list_places(session, city="Rabat")] == ["C"]
        assert len(list_places(session, category="museum")) == 2
        assert len(list_places(session, limit=1)) == 1
        assert count_places(session, city="Marrakech") == 2


def test_place_from_record_round_trip(session_factory):
    with session_scope(session_factory) as session:
        save_places(session, [_place(osm_type="node", osm_id=99)])
        record = list_places(session)[0]

        place = place_from_record(record)

        assert place.name == "Jardin Majorelle"
        assert place.city == "Marrakech"
        assert place.osm_type == "node"
        assert place.osm_id == 99


def test_tavily_cache_persists_results_and_expires(session_factory):
    payload = {
        "status": "ok",
        "results": [
            {
                "title": "Tarifs",
                "url": "https://example.test/tarifs",
                "content": "Billet 80 MAD.",
            }
        ],
    }

    save_tavily_search_cache(
        "a" * 64,
        payload,
        max_age_seconds=60,
        session_factory=session_factory,
    )

    cached = load_tavily_search_cache(
        "a" * 64,
        max_age_seconds=60,
        session_factory=session_factory,
    )
    assert cached == payload

    with session_scope(session_factory) as session:
        record = session.get(TavilySearchCacheRecord, "a" * 64)
        assert record is not None
        record.cached_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(
            seconds=120
        )

    expired = load_tavily_search_cache(
        "a" * 64,
        max_age_seconds=60,
        session_factory=session_factory,
    )
    assert expired is None
