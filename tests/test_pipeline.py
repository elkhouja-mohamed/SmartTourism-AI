"""Tests du pipeline collecte → normalisation → export → base locale."""

import json

import pytest

from backend.database.repository import count_places
from backend.database.session import (
    build_session_factory,
    create_engine_for_url,
    init_db,
    session_scope,
)
from tools import pipeline
from tools.collector import CollectedDataset
from tools.exporter import slugify
from tools.models import Place
from tools.pipeline import collect_and_store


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
    }
    data.update(overrides)
    return Place(**data)


def test_slugify_builds_safe_file_names():
    assert slugify("Marrakech") == "marrakech"
    assert slugify("Aït Ben Haddou") == "ait-ben-haddou"
    assert slugify("  ") == "ville"


def test_collect_and_store_persists_and_exports(
    monkeypatch, session_factory, tmp_path
):
    raw_places = [
        _place(name="Jardin Majorelle", osm_type="node", osm_id=1),
        _place(name="Jardin Majorelle", osm_type="node", osm_id=1),
    ]
    dataset = CollectedDataset(
        city="Marrakech",
        raw_places=raw_places,
        places=[_place(name="Jardin Majorelle", osm_type="node", osm_id=1)],
    )
    monkeypatch.setattr(
        pipeline,
        "collect_city_dataset",
        lambda city, limit, radius_meters: dataset,
    )
    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"

    report = collect_and_store(
        "Marrakech",
        session_factory=session_factory,
        raw_directory=raw_dir,
        processed_directory=processed_dir,
    )

    assert report.collected == 1
    assert report.inserted == 1
    assert report.updated == 0
    assert report.raw_file is not None
    assert report.processed_file is not None
    assert raw_dir.exists() and len(list(raw_dir.glob("*.json"))) == 1
    assert (processed_dir / "marrakech.json").exists()

    payload = json.loads((processed_dir / "marrakech.json").read_text(encoding="utf-8"))
    assert payload["city"] == "Marrakech"
    assert payload["count"] == 1
    assert payload["places"][0]["name"] == "Jardin Majorelle"

    with session_scope(session_factory) as session:
        assert count_places(session) == 1


def test_collect_and_store_is_idempotent(monkeypatch, session_factory, tmp_path):
    dataset = CollectedDataset(
        city="Marrakech",
        raw_places=[_place(osm_type="node", osm_id=1)],
        places=[_place(osm_type="node", osm_id=1)],
    )
    monkeypatch.setattr(
        pipeline,
        "collect_city_dataset",
        lambda city, limit, radius_meters: dataset,
    )

    first = collect_and_store(
        "Marrakech",
        session_factory=session_factory,
        raw_directory=tmp_path / "raw",
        processed_directory=tmp_path / "processed",
    )
    second = collect_and_store(
        "Marrakech",
        session_factory=session_factory,
        raw_directory=tmp_path / "raw",
        processed_directory=tmp_path / "processed",
    )

    assert first.inserted == 1
    assert second.inserted == 0
    assert second.updated == 0
    with session_scope(session_factory) as session:
        assert count_places(session) == 1


def test_collect_and_store_without_results_writes_nothing(
    monkeypatch, session_factory, tmp_path
):
    dataset = CollectedDataset(city="Inconnue", raw_places=[], places=[])
    monkeypatch.setattr(
        pipeline,
        "collect_city_dataset",
        lambda city, limit, radius_meters: dataset,
    )

    report = collect_and_store(
        "Inconnue",
        session_factory=session_factory,
        raw_directory=tmp_path / "raw",
        processed_directory=tmp_path / "processed",
    )

    assert report.collected == 0
    assert report.inserted == 0
    assert report.raw_file is None
    assert report.processed_file is None
    assert not (tmp_path / "raw").exists()
    assert not (tmp_path / "processed").exists()


def test_collect_and_store_can_skip_file_export(
    monkeypatch, session_factory, tmp_path
):
    dataset = CollectedDataset(
        city="Marrakech",
        raw_places=[_place(osm_type="node", osm_id=1)],
        places=[_place(osm_type="node", osm_id=1)],
    )
    monkeypatch.setattr(
        pipeline,
        "collect_city_dataset",
        lambda city, limit, radius_meters: dataset,
    )

    report = collect_and_store(
        "Marrakech",
        session_factory=session_factory,
        export_files=False,
        raw_directory=tmp_path / "raw",
        processed_directory=tmp_path / "processed",
    )

    assert report.inserted == 1
    assert report.raw_file is None
    assert report.processed_file is None
