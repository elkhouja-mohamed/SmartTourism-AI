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


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch):
    """Simule des domaines de test qui résolvent vers une IP publique."""
    monkeypatch.setattr(
        tariffs,
        "_resolve_host_ips",
        lambda hostname, port: ["93.184.216.34"],
    )


def _install_settings(monkeypatch, **overrides) -> Settings:
    settings = Settings(**overrides)
    monkeypatch.setattr(tariffs, "get_settings", lambda: settings)
    return settings


class FakeWebsiteResponse:
    def __init__(
        self,
        text: str,
        url: str,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
    ):
        self.text = text
        self.url = url
        self.status_code = status_code
        self.headers = headers or {}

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


def test_date_aware_feed_supports_estimates_and_authenticated_api(monkeypatch):
    settings = _install_settings(
        monkeypatch,
        official_tariff_feeds=(
            "https://prices.example/api?city={destination}&in={check_in}"
            "&out={check_out}&currency={currency}"
        ),
        official_tariff_api_key="feed-token",
        official_tariffs_enabled=True,
    )
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        payload = [{
            "name": "Riad Test",
            "category": "hotel",
            "destination": "Marrakech",
            "price": "800 MAD",
            "currency": "MAD",
            "source_name": "Plateforme de réservation partenaire",
            "source_url": "https://booking.example/riad-test",
            "reliability": "estimated",
        }]
        return FakeWebsiteResponse(json.dumps(payload), url), url

    monkeypatch.setattr(tariffs, "_safe_http_get", fake_get)
    quote = tariffs.lookup_official_tariff(
        "Riad Test",
        destination="Marrakech centre",
        category="hotel",
        currency="MAD",
        check_in_date="2027-04-10",
        check_out_date="2027-04-13",
    )

    assert quote is not None
    assert quote.amount == 800
    assert quote.reliability == "estimated"
    assert quote.is_official is False
    assert "city=Marrakech" in calls[0][0]
    assert "in=2027-04-10" in calls[0][0]
    assert "out=2027-04-13" in calls[0][0]
    assert calls[0][1]["headers"]["Authorization"] == "Bearer feed-token"


def test_missing_transport_mode_is_not_treated_as_free(monkeypatch):
    _install_settings(monkeypatch, official_tariff_feeds="")

    assert tariffs.resolve_transport_cost(
        {"distance_km": 2.0},
        destination="Marrakech",
        currency="MAD",
    ) is None

    walking = tariffs.resolve_transport_cost(
        {"mode": "foot", "distance_km": 2.0},
        destination="Marrakech",
        currency="MAD",
    )
    assert walking is not None
    assert walking["amount"] == 0
    assert walking["price_reliability"] == "free_mode"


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


def test_ssrf_url_policy_blocks_private_and_ambiguous_targets(monkeypatch):
    assert tariffs.is_safe_public_url(
        "https://exemple-public.example/visite",
        resolve_dns=True,
    )
    assert tariffs.is_safe_public_url("https://93.184.216.34/visite")
    unsafe_urls = (
        "http://localhost/admin",
        "http://localhost./admin",
        "http://127.0.0.1/admin",
        "http://[::1]/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.1/interne",
        "http://192.168.1.10/interne",
        "http://2130706433/admin",
        "http://127.1/admin",
        "http://0x7f000001/admin",
        "http://intranet/tarifs",
        "https://user:pass@example.com/",
        "https://example.com:8443/",
        "ftp://example.com/tarifs",
        "file:///etc/passwd",
        "https://example.com/chemin\\interne",
        "https://example.com/esp ace",
        "",
        None,
    )
    for unsafe in unsafe_urls:
        assert not tariffs.is_safe_public_url(unsafe, resolve_dns=True), unsafe

    monkeypatch.setattr(
        tariffs,
        "_resolve_host_ips",
        lambda hostname, port: ["10.0.0.8"],
    )
    assert not tariffs.is_safe_public_url(
        "https://nom-public.example/tarifs",
        resolve_dns=True,
    )
    monkeypatch.setattr(
        tariffs,
        "_resolve_host_ips",
        lambda hostname, port: ["93.184.216.34", "127.0.0.1"],
    )
    assert not tariffs.is_safe_public_url(
        "https://double-resolution.example/tarifs",
        resolve_dns=True,
    )

    def failing_dns(hostname, port):
        raise OSError("DNS indisponible")

    monkeypatch.setattr(tariffs, "_resolve_host_ips", failing_dns)
    assert not tariffs.is_safe_public_url(
        "https://dns-en-panne.example/tarifs",
        resolve_dns=True,
    )


def test_safe_fetch_blocks_private_dns_and_private_redirects(monkeypatch):
    _install_settings(
        monkeypatch,
        official_tariffs_enabled=True,
        official_tariff_feeds="",
    )
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return FakeWebsiteResponse("", url, status_code=302, headers={})

    monkeypatch.setattr(tariffs.httpx, "get", fake_get)
    monkeypatch.setattr(
        tariffs,
        "_resolve_host_ips",
        lambda hostname, port: (
            ["10.0.0.5"] if hostname == "interne.example" else ["93.184.216.34"]
        ),
    )

    assert (
        tariffs.find_website_offer(
            {"name": "Lieu interne", "website": "https://interne.example/offre"},
            currency="MAD",
        )
        is None
    )
    assert calls == []

    # Un domaine public qui redirige vers une cible privée est bloqué avant
    # de suivre la redirection.
    monkeypatch.setattr(
        tariffs.httpx,
        "get",
        lambda url, **kwargs: (
            calls.append((url, kwargs))
            or FakeWebsiteResponse(
                "",
                url,
                status_code=302,
                headers={"location": "http://127.0.0.1/admin"},
            )
        ),
    )
    assert (
        tariffs.find_website_offer(
            {"name": "Redirection piégée", "website": "https://public.example/redirection"},
            currency="MAD",
        )
        is None
    )
    assert len(calls) == 1
    assert calls[0][0] == "https://public.example/redirection"
    assert calls[0][1]["follow_redirects"] is False
    assert calls[0][1]["timeout"] == 4.0

    # Redirection vers un hôte dont la résolution DNS est privée : même blocage.
    tariffs.reset_tariff_state()
    calls.clear()

    def redirect_to_internal(url, **kwargs):
        calls.append((url, kwargs))
        if url == "https://public.example/redirection":
            return FakeWebsiteResponse(
                "",
                url,
                status_code=302,
                headers={"location": "https://interne.example/secret"},
            )
        raise AssertionError("La cible privée ne doit jamais être appelée")

    monkeypatch.setattr(tariffs.httpx, "get", redirect_to_internal)
    assert (
        tariffs.find_website_offer(
            {"name": "Redirection DNS", "website": "https://public.example/redirection"},
            currency="MAD",
        )
        is None
    )
    assert [url for url, _ in calls] == ["https://public.example/redirection"]

    # Un flux tarifaire configuré vers un hôte interne est également refusé.
    calls.clear()
    monkeypatch.setattr(
        tariffs,
        "_resolve_host_ips",
        lambda hostname, port: ["10.0.0.5"],
    )
    _install_settings(
        monkeypatch,
        official_tariffs_enabled=True,
        official_tariff_feeds="https://interne.example/flux.json",
    )
    assert (
        tariffs.lookup_official_tariff(
            "Musée de Marrakech",
            destination="Marrakech",
            currency="MAD",
        )
        is None
    )
    assert [url for url, _ in calls] == []


def test_safe_fetch_follows_validated_public_redirects(monkeypatch):
    _install_settings(
        monkeypatch,
        official_tariffs_enabled=True,
        official_tariff_feeds="",
    )
    calls = []
    html = (
        '<script type="application/ld+json">'
        '{"@type": "Offer", "price": "25", "priceCurrency": "MAD"}'
        "</script>"
    )

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        if url == "https://public.example/ancien":
            return FakeWebsiteResponse(
                "",
                url,
                status_code=302,
                headers={"location": "/nouvelle-offre"},
            )
        if url == "https://public.example/nouvelle-offre":
            return FakeWebsiteResponse(html, url)
        raise AssertionError(f"URL inattendue: {url}")

    monkeypatch.setattr(tariffs.httpx, "get", fake_get)

    quote = tariffs.find_website_offer(
        {"name": "Musée redirigé", "website": "https://public.example/ancien"},
        currency="MAD",
    )
    assert quote is not None
    assert quote.amount == 25.0
    assert quote.currency == "MAD"
    assert quote.source_url == "https://public.example/nouvelle-offre"
    assert quote.source_name == "public.example"
    assert [url for url, _ in calls] == [
        "https://public.example/ancien",
        "https://public.example/nouvelle-offre",
    ]
    assert all(kwargs["follow_redirects"] is False for _, kwargs in calls)

    calls.clear()
    monkeypatch.setattr(
        tariffs.httpx,
        "get",
        lambda url, **kwargs: (
            calls.append((url, kwargs))
            or FakeWebsiteResponse(
                "",
                url,
                status_code=302,
                headers={"location": "/boucle"},
            )
        ),
    )
    tariffs.reset_tariff_state()
    assert (
        tariffs.find_website_offer(
            {"name": "Boucle", "website": "https://boucle.example/start"},
            currency="MAD",
        )
        is None
    )
    assert len(calls) == 4


def test_per_person_transport_tariff_is_multiplied_for_travelers(monkeypatch, tmp_path):
    feed = _write_json_feed(
        tmp_path,
        [
            {
                "name": "Navette aéroport",
                "category": "transport",
                "destination": "Marrakech",
                "mode": "bus",
                "unit": "per_person",
                "price": "30",
                "currency": "MAD",
                "source_name": "Régie locale",
                "source_url": "https://transport.gov.ma/navette",
                "reliability": "official",
            }
        ],
    )
    _install_settings(
        monkeypatch,
        official_tariff_feeds=str(feed),
        official_tariffs_enabled=True,
    )
    tariffs.reset_tariff_state()

    cost = tariffs.resolve_transport_cost(
        {"mode": "bus", "distance_km": 8.0},
        destination="Marrakech",
        currency="MAD",
        adults=3,
    )

    assert cost is not None
    assert cost["amount"] == 90.0
    assert cost["price_reliability"] == "official"
