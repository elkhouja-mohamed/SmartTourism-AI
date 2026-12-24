from datetime import UTC, datetime
from types import SimpleNamespace

from tools import amadeus, exchange_rates
from planner.budget import calculate_planning_budget
from tools.models import GeoPoint


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("HTTP error")

    def json(self):
        return self.payload


def test_amadeus_requires_production_credentials_and_date_party(monkeypatch):
    calls = []
    settings = SimpleNamespace(
        amadeus_environment="production",
        amadeus_api_key="client-id",
        amadeus_api_secret="client-secret",
        official_tariff_timeout_seconds=1.0,
    )
    monkeypatch.setattr(amadeus, "get_settings", lambda: settings)
    monkeypatch.setattr(amadeus, "geocode", lambda _destination: GeoPoint(latitude=48.86, longitude=2.35))

    def fake_post(url, **kwargs):
        calls.append(("POST", url, kwargs))
        return FakeResponse({"access_token": "token", "expires_in": 3600})

    def fake_get(url, **kwargs):
        calls.append(("GET", url, kwargs))
        if url.endswith("/by-geocode"):
            return FakeResponse({"data": [{"hotelId": "PAR123", "name": "Hotel Lumiere"}]})
        return FakeResponse({
            "meta": {"links": {"self": "https://api.amadeus.com/offers?q=1"}},
            "data": [{
                "available": True,
                "hotel": {"hotelId": "PAR123", "name": "Hotel Lumiere"},
                "offers": [{"price": {"total": "480.00", "currency": "EUR"}}],
            }],
        })

    monkeypatch.setattr(amadeus.httpx, "post", fake_post)
    monkeypatch.setattr(amadeus.httpx, "get", fake_get)
    amadeus.reset_amadeus_token_cache()
    quote = amadeus.lookup_hotel_offer(
        "Hotel Lumiere", destination="Paris", check_in_date="2027-04-01",
        check_out_date="2027-04-04", adults=2, currency="EUR",
    )

    assert quote is not None
    assert quote["amount"] == 480.0
    assert quote["currency"] == "EUR"
    assert quote["adults"] == 2
    assert quote["check_in_date"] == "2027-04-01"
    assert quote["check_out_date"] == "2027-04-04"
    offer_params = calls[-1][2]["params"]
    assert offer_params["adults"] == 2
    assert offer_params["checkInDate"] == "2027-04-01"
    assert offer_params["checkOutDate"] == "2027-04-04"
    assert quote["source_url"] == "https://api.amadeus.com/offers?q=1"
    amadeus.reset_amadeus_token_cache()


def test_amadeus_test_inventory_never_becomes_a_user_price(monkeypatch):
    settings = SimpleNamespace(amadeus_environment="test", amadeus_api_key="", amadeus_api_secret="")
    monkeypatch.setattr(amadeus, "get_settings", lambda: settings)
    assert amadeus.lookup_hotel_offer(
        "Hotel", destination="Paris", check_in_date="2027-04-01",
        check_out_date="2027-04-02",
    ) is None


def test_exchange_rates_converts_using_provider_timestamp_and_source(monkeypatch):
    settings = SimpleNamespace(
        openexchangerates_app_id="test-app-id",
        official_tariff_timeout_seconds=1.0,
    )
    monkeypatch.setattr(exchange_rates, "get_settings", lambda: settings)
    timestamp = int(datetime(2026, 12, 24, 10, tzinfo=UTC).timestamp())
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse({
            "base": "USD",
            "timestamp": timestamp,
            "rates": {"EUR": 0.8, "MAD": 10.0},
        })

    monkeypatch.setattr(exchange_rates.httpx, "get", fake_get)
    exchange_rates.reset_exchange_rate_cache()
    result = exchange_rates.convert_to_mad(8, "EUR")

    assert result is not None
    assert result["amount"] == 100.0
    assert result["currency"] == "MAD"
    assert result["rate"] == 12.5
    assert result["retrieved_at"] == "2026-12-24T10:00:00+00:00"
    assert result["source_url"] == exchange_rates.API_URL
    assert calls[0][1]["params"]["app_id"] == "test-app-id"
    exchange_rates.reset_exchange_rate_cache()


def test_exchange_rates_uses_keyless_daily_provider_when_no_app_id(monkeypatch):
    settings = SimpleNamespace(
        openexchangerates_app_id="", official_tariff_timeout_seconds=1.0
    )
    monkeypatch.setattr(exchange_rates, "get_settings", lambda: settings)
    timestamp = int(datetime(2026, 12, 24, 10, tzinfo=UTC).timestamp())
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse({
            "result": "success",
            "base_code": "USD",
            "time_last_update_unix": timestamp,
            "rates": {"EUR": 0.8, "MAD": 10.0},
        })

    monkeypatch.setattr(exchange_rates.httpx, "get", fake_get)
    exchange_rates.reset_exchange_rate_cache()
    result = exchange_rates.convert_to_mad(8, "EUR")
    assert result is not None
    assert result["amount"] == 100.0
    assert result["source_url"] == exchange_rates.OPEN_API_URL
    assert result["attribution_url"] == "https://www.exchangerate-api.com"
    assert calls[0][0] == exchange_rates.OPEN_API_URL
    assert calls[0][1]["params"] is None
    exchange_rates.reset_exchange_rate_cache()


def test_exchange_rates_returns_unavailable_when_live_provider_fails(monkeypatch):
    import httpx

    settings = SimpleNamespace(
        openexchangerates_app_id="", official_tariff_timeout_seconds=1.0
    )
    monkeypatch.setattr(exchange_rates, "get_settings", lambda: settings)
    monkeypatch.setattr(
        exchange_rates.httpx,
        "get",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(httpx.ConnectError("offline")),
    )
    exchange_rates.reset_exchange_rate_cache()
    assert exchange_rates.convert_to_mad(10, "EUR") is None


def test_hotel_name_mismatch_does_not_reuse_another_property_rate(monkeypatch):
    settings = SimpleNamespace(
        amadeus_environment="production",
        amadeus_api_key="client-id",
        amadeus_api_secret="client-secret",
        official_tariff_timeout_seconds=1.0,
    )
    monkeypatch.setattr(amadeus, "get_settings", lambda: settings)
    monkeypatch.setattr(amadeus, "geocode", lambda _destination: GeoPoint(latitude=48.86, longitude=2.35))
    monkeypatch.setattr(amadeus, "_access_token", lambda: "token")
    monkeypatch.setattr(
        amadeus,
        "_get_json",
        lambda path, **_kwargs: (
            {"data": [{"hotelId": "PAR999", "name": "Different Hotel"}]}
            if path.endswith("by-geocode")
            else {"data": [{"hotel": {"hotelId": "PAR999"}, "offers": [{"price": {"total": "1", "currency": "EUR"}}]}]}
        ),
    )
    assert amadeus.lookup_hotel_offer(
        "Requested Hotel", destination="Paris", check_in_date="2027-04-01",
        check_out_date="2027-04-02", adults=1,
    ) is None


def test_budget_uses_live_fx_and_keeps_original_price_provenance(monkeypatch):
    monkeypatch.setattr(
        "tools.budget.convert_to_mad",
        lambda amount, currency: {
            "amount": amount * 11,
            "currency": "MAD",
            "rate": 11.0,
            "source_name": "Exchange provider",
            "source_url": "https://rates.example/latest",
            "retrieved_at": "2026-12-24T10:00:00+00:00",
        },
    )
    report = calculate_planning_budget(
        "Paris", days=2, budget=500, currency="MAD",
        items=[{
            "name": "Hôtel", "category": "hotel", "price": "100 EUR",
            "price_reliability": "official", "price_source_url": "https://hotel.example/offer",
        }],
    )
    assert report["known_total"] == 1100.0
    assert report["breakdown"]["lodging"] == 1100.0
    assert report["breakdown"]["food"] == 0.0
    assert report["known_items"][0]["original_amount"] == 100.0
    assert report["known_items"][0]["original_currency"] == "EUR"
    assert report["known_items"][0]["exchange_rate"] == 11.0
    assert report["known_items"][0]["exchange_source_url"] == "https://rates.example/latest"
    assert report["budget_status"] == "over_budget"
