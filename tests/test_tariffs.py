"""Tests des connecteurs tarifaires officiels et de la traçabilité des prix."""

from __future__ import annotations

import json

import httpx
import pytest

from backend.core.config import Settings
from tools import tariffs


@pytest.fixture(autouse=True)
def _reset_tariff_state():
    tariffs.reset_tariff_state()
    yield
    tariffs.reset_tariff_state()


def _install_settings(monkeypatch, **overrides) -> Settings:
    settings = Settings(**overrides)
    monkeypatch.setattr(tariffs, "get_settings", lambda: settings)
    return settings


class FakeWebsiteResponse:
    def __init__(self, text: str, url: str, status_code: int = 200):
        self.text = text
        self.url = url
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "HTTP error",
                request=httpx.Request("GET", self.url),
                response=httpx.Response(self.status_code),
            )


def _write_json_feed(tmp_path, entries):
    path = tmp_path / "tarifs.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def test_official_json_feed_lookup_returns_traceable_quote(monkeypatch, tmp_path):
    feed = _write_json_feed(
        tmp_path,
        [
            {
                "name": "Musée ignoré",
                "category": "museum",
                "destination": "Marrakech",
                "price": "50",
                "currency": "EUR",
                "source_url": "https://tourisme.gov.ma/tarifs",
            },
            {
                "name": "Musée de Marrakech",
                "category": "museum",
                "destination": "Marrakech",
                "price": "70",
                "currency": "MAD",
                "source_name": "Ministère du Tourisme",
                "source_url": "https://tourisme.gov.ma/tarifs",
                "retrieved_at": "2026-12-20T10:00:00Z",
                "reliability": "official",
            },
            {
                "name": "Musée expiré",
                "category": "museum",
                "destination": "Marrakech",
                "price": "10",
                "currency": "MAD",
                "source_url": "https://tourisme.gov.ma/tarifs",
                "valid_until": "2020-01-01T00:00:00Z",
            },
            {
                "name": "Musée sans devise",
                "category": "museum",
                "destination": "Marrakech",
                "price": "30",
                "source_url": "https://tourisme.gov.ma/tarifs",
            },
            {
                "name": "Musée localhost",
                "category": "museum",
                "destination": "Marrakech",
                "price": "20",
                "currency": "MAD",
                "source_url": "http://localhost/tarifs",
            },
            {
                "name": "Musée non vérifié",
                "category": "museum",
                "destination": "Marrakech",
                "price": "15",
                "currency": "MAD",
                "source_url": "https://exemple.org/tarifs",
                "reliability": "unverified",
            },
            {
                "name": "Entrée gratuite officielle",
                "category": "museum",
                "destination": "Marrakech",
                "price": 0,
                "currency": "MAD",
                "source_name": "Ministère du Tourisme",
                "source_url": "https://tourisme.gov.ma/gratuit",
            },
            {
                "name": "Entrée zéro sans devise",
                "category": "museum",
                "destination": "Marrakech",
                "price": 0,
                "source_url": "https://tourisme.gov.ma/sans-devise",
            },
        ],
    )
    _install_settings(
        monkeypatch,
        official_tariff_feeds=str(feed),
        official_tariffs_enabled=True,
    )

    quote = tariffs.lookup_official_tariff(
        "Musée de Marrakech",
        destination="Marrakech",
        category="museum",
        currency="MAD",
    )

    assert quote is not None
    assert quote.amount == 70.0
    assert quote.currency == "MAD"
    assert quote.source_name == "Ministère du Tourisme"
    assert quote.source_url == "https://tourisme.gov.ma/tarifs"
    assert quote.reliability == "official"
    assert quote.is_official is True
    assert quote.provider == "official_feed"
    assert quote.retrieved_at.isoformat() == "2026-12-20T10:00:00+00:00"

    # Aucune conversion de devise ni tarif absent ne doit être inventé.
    assert (
        tariffs.lookup_official_tariff(
            "Musée de Marrakech",
            destination="Marrakech",
            category="museum",
            currency="EUR",
        )
        is None
    )
    assert (
        tariffs.lookup_official_tariff(
            "Musée sans devise",
            destination="Marrakech",
            category="museum",
            currency="MAD",
        )
        is None
    )
    assert (
        tariffs.lookup_official_tariff(
            "Musée non vérifié",
            destination="Marrakech",
            category="museum",
            currency="MAD",
        )
        is None
    )
    assert (
        tariffs.lookup_official_tariff(
            "Lieu inconnu",
            destination="Marrakech",
            currency="MAD",
        )
        is None
    )
    zero = tariffs.lookup_official_tariff(
        "Entrée gratuite officielle",
        destination="Marrakech",
        category="museum",
        currency="MAD",
    )
    assert zero is not None
    assert zero.amount == 0.0
    assert zero.reliability == "official"
    assert (
        tariffs.lookup_official_tariff(
            "Entrée zéro sans devise",
            destination="Marrakech",
            category="museum",
            currency="MAD",
        )
        is None
    )
    assert (
        tariffs.lookup_official_tariff(
            "Musée de Marrakech",
            destination="Rabat",
            category="museum",
            currency="MAD",
        )
        is None
    )


def test_official_csv_feed_is_supported(monkeypatch, tmp_path):
    feed = tmp_path / "tarifs.csv"
    feed.write_text(
        "name,category,destination,price,currency,source_name,source_url\n"
        "Jardin Majorelle,attraction,Marrakech,100,MAD,Office du Tourisme,"
        "https://tourisme.gov.ma/jardin\n",
        encoding="utf-8",
    )
    _install_settings(
        monkeypatch,
        official_tariff_feeds=str(feed),
        official_tariffs_enabled=True,
    )

    quote = tariffs.lookup_official_tariff(
        "Jardin Majorelle",
        destination="Marrakech",
        category="attraction",
        currency="MAD",
    )
    assert quote is not None
    assert quote.amount == 100.0
    assert quote.source_name == "Office du Tourisme"
    assert quote.source_url == "https://tourisme.gov.ma/jardin"


def test_website_jsonld_offer_enriches_place_without_inventing(monkeypatch):
    _install_settings(
        monkeypatch,
        official_tariff_feeds="",
        official_tariffs_enabled=True,
    )
    html = """
    <html><head>
      <script type="application/ld+json">
        {"@type": "Offer", "price": "80", "priceCurrency": "MAD"}
      </script>
    </head></html>
    """
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        return FakeWebsiteResponse(html, url)

    monkeypatch.setattr(tariffs.httpx, "get", fake_get)

    place = {
        "name": "Musée de Marrakech",
        "category": "museum",
        "website": "https://musee.example/visite",
        "price": None,
    }
    enriched = tariffs.enrich_place_with_official_tariff(
        place,
        destination="Marrakech",
        currency="MAD",
    )

    assert calls == ["https://musee.example/visite"]
    assert enriched["price"] == "80 MAD"
    assert enriched["price_currency"] == "MAD"
    assert enriched["price_source"] == "official_website"
    assert enriched["price_source_name"] == "musee.example"
    assert enriched["price_source_url"] == "https://musee.example/visite"
    assert enriched["price_reliability"] == "official_website"
    assert enriched["price_retrieved_at"] is not None

    # Une offre sans devise explicite ne doit pas être interprétée.
    html_no_currency = """
    <script type="application/ld+json">
      {"@type": "Offer", "price": "80"}
    </script>
    """
    monkeypatch.setattr(
        tariffs.httpx,
        "get",
        lambda url, **kwargs: FakeWebsiteResponse(
            html_no_currency,
            url,
        ),
    )
    tariffs.reset_tariff_state()
    missing_currency = tariffs.enrich_place_with_official_tariff(
        {
            "name": "Musée sans devise",
            "category": "museum",
            "website": "https://musee.example/sans-devise",
        },
        destination="Marrakech",
        currency="MAD",
    )
    assert missing_currency.get("price") is None
    assert "price_source_url" not in missing_currency


def test_website_meta_offer_and_unsafe_or_failing_websites(monkeypatch):
    _install_settings(monkeypatch, official_tariff_feeds="")
    html = (
        '<meta property="product:price:amount" content="45">'
        '<meta property="product:price:currency" content="MAD">'
    )
    monkeypatch.setattr(
        tariffs.httpx,
        "get",
        lambda url, **kwargs: FakeWebsiteResponse(html, url),
    )
    quote = tariffs.find_website_offer(
        {"name": "Atelier", "category": "activity", "website": "https://atelier.example/"},
        currency="MAD",
    )
    assert quote is not None
    assert quote.amount == 45.0
    assert quote.currency == "MAD"
    assert quote.reliability == "official_website"

    calls = []
    monkeypatch.setattr(
        tariffs.httpx,
        "get",
        lambda url, **kwargs: calls.append(url),
    )
    for unsafe in (
        "http://localhost/admin",
        "http://127.0.0.1/admin",
        "javascript:alert(1)",
        "",
        None,
    ):
        assert (
            tariffs.find_website_offer(
                {"name": "Lieu", "website": unsafe},
                currency="MAD",
            )
            is None
        )
    assert calls == []

    def failing_get(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(tariffs.httpx, "get", failing_get)
    tariffs.reset_tariff_state()
    assert (
        tariffs.find_website_offer(
            {"name": "Lieu", "website": "https://indisponible.example"},
            currency="MAD",
        )
        is None
    )


def test_enrich_program_respects_website_lookup_limit(monkeypatch):
    _install_settings(
        monkeypatch,
        official_tariff_feeds="",
        official_tariffs_enabled=True,
        official_tariff_max_lookups=1,
    )
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        html = (
            '<script type="application/ld+json">'
            '{"@type": "Offer", "price": "30", "priceCurrency": "MAD"}'
            "</script>"
        )
        return FakeWebsiteResponse(html, url)

    monkeypatch.setattr(tariffs.httpx, "get", fake_get)
    program = {
        "destination": "Marrakech",
        "currency": "MAD",
        "items": [
            {
                "day": 1,
                "places": [
                    {
                        "name": "Lieu 1",
                        "category": "attraction",
                        "website": "https://lieu1.example",
                    },
                    {
                        "name": "Lieu 2",
                        "category": "attraction",
                        "website": "https://lieu2.example",
                    },
                ],
            }
        ],
    }
    enriched = tariffs.enrich_program_with_official_tariffs(
        program,
        destination="Marrakech",
        currency="MAD",
    )
    assert calls == ["https://lieu1.example"]
    assert enriched["items"][0]["places"][0]["price"] == "30 MAD"
    assert enriched["items"][0]["places"][1].get("price") is None


def test_official_feed_annotates_and_overrides_declared_price(monkeypatch, tmp_path):
    feed = _write_json_feed(
        tmp_path,
        [
            {
                "name": "Musée de Marrakech",
                "category": "museum",
                "destination": "Marrakech",
                "price": "70",
                "currency": "MAD",
                "source_name": "Ministère du Tourisme",
                "source_url": "https://tourisme.gov.ma/tarifs",
            }
        ],
    )
    _install_settings(
        monkeypatch,
        official_tariff_feeds=str(feed),
        official_tariffs_enabled=True,
    )
    place = {
        "name": "Musée de Marrakech",
        "category": "museum",
        "price": "90 MAD",
        "price_currency": "MAD",
        "source_name": "OpenStreetMap (Overpass)",
        "source_url": "https://www.openstreetmap.org/way/1",
    }
    enriched = tariffs.annotate_price_provenance(place)
    assert enriched["price_source"] == "source_declared"
    assert enriched["price_source_url"] == "https://www.openstreetmap.org/way/1"
    assert enriched["price_source_name"] == "OpenStreetMap (Overpass)"
    assert enriched["price_reliability"] == "open_data"

    official = tariffs.enrich_place_with_official_tariff(
        place,
        destination="Marrakech",
        currency="MAD",
    )
    assert official["price"] == "70 MAD"
    assert official["price_source"] == "official_feed"
    assert official["price_source_name"] == "Ministère du Tourisme"
    assert official["price_source_url"] == "https://tourisme.gov.ma/tarifs"
    assert official["price_reliability"] == "official"


def test_resolve_transport_cost_only_returns_official_or_free_costs(
    monkeypatch, tmp_path
):
    _install_settings(monkeypatch, official_tariff_feeds="")

    foot = tariffs.resolve_transport_cost(
        {"mode": "foot", "distance_km": 2.0},
        destination="Marrakech",
        currency="MAD",
    )
    assert foot is not None
    assert foot["amount"] == 0.0
    assert foot["price_source"] == "free_mode"
    assert foot["price_reliability"] == "free_mode"
    assert (
        tariffs.resolve_transport_cost(
            {"mode": "car", "distance_km": 2.0},
            destination="Marrakech",
            currency="MAD",
        )
        is None
    )

    feed = _write_json_feed(
        tmp_path,
        [
            {
                "name": "Taxi aéroport",
                "category": "transport",
                "destination": "Marrakech",
                "mode": "car",
                "unit": "per_trip",
                "price": "150",
                "currency": "MAD",
                "source_name": "Taxi officiel",
                "source_url": "https://transport.gov.ma/taxi",
            },
            {
                "name": "Location vélo",
                "category": "transport",
                "destination": "Marrakech",
                "mode": "bike",
                "unit": "per_km",
                "price": "2",
                "currency": "MAD",
                "source_name": "Vélos officiels",
                "source_url": "https://transport.gov.ma/velos",
            },
        ],
    )
    _install_settings(monkeypatch, official_tariff_feeds=str(feed))
    tariffs.reset_tariff_state()
    car = tariffs.resolve_transport_cost(
        {"mode": "car", "distance_km": 8.0},
        destination="Marrakech",
        currency="MAD",
    )
    assert car is not None
    assert car["amount"] == 150.0
    assert car["price_source_url"] == "https://transport.gov.ma/taxi"
    assert car["price_reliability"] == "official"
    assert (
        tariffs.resolve_transport_cost(
            {"mode": "car", "distance_km": 8.0},
            destination="Rabat",
            currency="MAD",
        )
        is None
    )
    bike = tariffs.resolve_transport_cost(
        {"mode": "bike", "distance_km": 5.0},
        destination="Marrakech",
        currency="MAD",
    )
    assert bike is not None
    assert bike["amount"] == 10.0
    assert bike["price_source_url"] == "https://transport.gov.ma/velos"
    assert (
        tariffs.resolve_transport_cost(
            {"mode": "bike", "distance_km": None},
            destination="Marrakech",
            currency="MAD",
        )
        is None
    )


def test_tariff_connectors_reject_missing_or_unsupported_currency(monkeypatch):
    _install_settings(
        monkeypatch,
        official_tariffs_enabled=True,
        official_tariff_feeds="",
    )
    calls = []
    monkeypatch.setattr(
        tariffs.httpx,
        "get",
        lambda *args, **kwargs: calls.append(args),
    )

    for currency in (None, "", "ZZZ"):
        assert (
            tariffs.lookup_official_tariff(
                "Musée de Marrakech",
                destination="Marrakech",
                currency=currency,
            )
            is None
        )
        assert (
            tariffs.find_website_offer(
                {
                    "name": "Musée de Marrakech",
                    "category": "museum",
                    "website": "https://musee.example/visite",
                },
                currency=currency,
            )
            is None
        )
        assert (
            tariffs.resolve_transport_cost(
                {"mode": "foot", "distance_km": 2.0},
                destination="Marrakech",
                currency=currency,
            )
            is None
        )
        enriched = tariffs.enrich_place_with_official_tariff(
            {
                "name": "Musée de Marrakech",
                "category": "museum",
                "website": "https://musee.example/visite",
            },
            destination="Marrakech",
            currency=currency,
        )
        assert enriched.get("price") is None
    assert calls == []
