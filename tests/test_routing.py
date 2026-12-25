"""Tests des distances/temps réels (OSRM) et du plan de déplacement."""

from __future__ import annotations

import json
from itertools import pairwise

import httpx
import pytest

from backend.core.config import Settings
from backend.schemas.agent import AgentResponse
from backend.schemas.conversation import ConversationMessageResponse
from backend.schemas.planning import LatestPlanResponse
from planner.budget import calculate_planning_budget
from planner.itinerary import attach_travel_plan
from tools import routing, tariffs


@pytest.fixture(autouse=True)
def _reset_state():
    routing.reset_routing_state()
    tariffs.reset_tariff_state()
    yield
    routing.reset_routing_state()
    tariffs.reset_tariff_state()


def _settings(monkeypatch, **overrides) -> Settings:
    settings = Settings(**overrides)
    for module in (routing, tariffs):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    import planner.itinerary as itinerary_module

    monkeypatch.setattr(itinerary_module, "get_settings", lambda: settings)
    return settings


class FakeRoutingResponse:
    def __init__(self, payload, *, status_code: int = 200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "HTTP error",
                request=httpx.Request("GET", "https://routing.test"),
                response=httpx.Response(self.status_code),
            )

    def json(self):
        return self.payload


def _points():
    return [
        {"name": "Jardin Majorelle", "latitude": 31.641, "longitude": -8.003},
        {"name": "Médersa Ben Youssef", "latitude": 31.632, "longitude": -7.987},
        {"name": "Place Jemaa el-Fna", "latitude": 31.626, "longitude": -7.989},
    ]


def test_normalize_routing_url_converts_legacy_osrm_api_links():
    legacy_foot = (
        "https://routing.openstreetmap.de/routed-foot/route/v1/foot/"
        "-8.003000,31.641000;-7.987000,31.632000;"
        "-7.989000,31.626000?overview=false&steps=false&alternatives=false"
    )
    expected_foot = (
        "https://www.openstreetmap.org/directions"
        "?engine=fossgis_osrm_foot&route="
        "31.641000,-8.003000;31.632000,-7.987000;31.626000,-7.989000"
    )
    assert routing.normalize_routing_url(legacy_foot) == expected_foot
    assert routing.normalize_routing_url(expected_foot) == expected_foot

    legacy_bike = (
        "https://routing.openstreetmap.de/routed-bike/route/v1/bike/"
        "-8.003000,31.641000;-7.987000,31.632000"
    )
    assert "engine=fossgis_osrm_bike" in routing.normalize_routing_url(legacy_bike)
    legacy_car = (
        "https://router.project-osrm.org/route/v1/driving/"
        "-8.003000,31.641000;-7.987000,31.632000?overview=false"
    )
    assert "engine=fossgis_osrm_car" in routing.normalize_routing_url(legacy_car)

    assert routing.normalize_routing_url("https://example.org/page") == (
        "https://example.org/page"
    )
    assert routing.normalize_routing_url("javascript:alert(1)") == (
        "javascript:alert(1)"
    )
    assert routing.normalize_routing_url(legacy_foot.rsplit(";", 1)[0]) != legacy_foot
    malformed = (
        "https://routing.openstreetmap.de/routed-foot/route/v1/foot/not-a-coordinate"
    )
    assert routing.normalize_routing_url(malformed) == malformed
    assert routing.normalize_routing_url(None) is None

    normalized = routing.normalize_routing_urls(
        {
            "items": [
                {
                    "travel_legs": [
                        {"source_url": legacy_foot, "source_api_url": legacy_foot}
                    ]
                }
            ],
            "travel_summary": {"sources": [{"name": "OSRM", "url": legacy_foot}]},
            "source_api_url": legacy_foot,
        }
    )
    leg = normalized["items"][0]["travel_legs"][0]
    assert leg["source_url"] == expected_foot
    assert leg["source_api_url"] == legacy_foot
    assert normalized["travel_summary"]["sources"][0]["url"] == expected_foot
    assert normalized["source_api_url"] == legacy_foot


def test_api_schemas_expose_readable_links_for_saved_legacy_programs():
    legacy_foot = (
        "https://routing.openstreetmap.de/routed-foot/route/v1/foot/"
        "-8.003000,31.641000;-7.987000,31.632000?overview=false"
    )
    expected = (
        "https://www.openstreetmap.org/directions"
        "?engine=fossgis_osrm_foot&route="
        "31.641000,-8.003000;31.632000,-7.987000"
    )
    program = {
        "destination": "Marrakech",
        "travel_summary": {"sources": [{"name": "OSRM", "url": legacy_foot}]},
        "items": [
            {
                "day": 1,
                "travel_legs": [
                    {"from_name": "A", "to_name": "B", "source_url": legacy_foot}
                ],
                "transport_items": [
                    {"name": "Trajet A → B", "source_url": legacy_foot}
                ],
            }
        ],
    }

    agent = AgentResponse(query="q", intent="trip_planning", response="ok", program=program)
    assert agent.program["items"][0]["travel_legs"][0]["source_url"] == expected
    assert agent.program["items"][0]["transport_items"][0]["source_url"] == expected
    assert agent.program["travel_summary"]["sources"][0]["url"] == expected

    latest = LatestPlanResponse(found=True, program=program)
    assert latest.program["items"][0]["travel_legs"][0]["source_url"] == expected

    from datetime import UTC, datetime

    message = ConversationMessageResponse(
        id=1,
        role="assistant",
        content="ok",
        details={"program": program},
        created_at=datetime.now(UTC),
    )
    assert message.details["program"]["items"][0]["travel_legs"][0]["source_url"] == expected


def test_route_path_calls_osrm_once_for_all_waypoints_and_caches(monkeypatch):
    settings = _settings(
        monkeypatch,
        routing_foot_url="https://routing.example.test/foot",
    )
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return FakeRoutingResponse(
            {
                "code": "Ok",
                "routes": [
                    {
                        "legs": [
                            {"distance": 1200.0, "duration": 900.0},
                            {"distance": 800.0, "duration": 600.0},
                        ]
                    }
                ],
            }
        )

    monkeypatch.setattr(routing.httpx, "get", fake_get)

    legs = routing.route_path(_points(), "foot")

    assert len(calls) == 1
    url = calls[0][0]
    assert url.startswith("https://routing.example.test/foot/route/v1/foot/")
    assert "-8.003000,31.641000;-7.987000,31.632000;-7.989000,31.626000" in url
    assert calls[0][1]["timeout"] == settings.routing_timeout_seconds
    assert len(legs) == 2
    assert legs[0]["from_name"] == "Jardin Majorelle"
    assert legs[0]["to_name"] == "Médersa Ben Youssef"
    assert legs[0]["distance_km"] == 1.2
    assert legs[0]["duration_minutes"] == 15.0
    assert legs[0]["is_estimate"] is False
    assert legs[0]["status"] == "ok"
    assert legs[0]["source"] == "osrm"
    assert legs[0]["source_api_url"] == url
    assert legs[0]["source_url"] == (
        "https://www.openstreetmap.org/directions"
        "?engine=fossgis_osrm_foot&route="
        "31.641000,-8.003000;31.632000,-7.987000;31.626000,-7.989000"
    )
    assert legs[0]["source_name"] == "OSRM (OpenStreetMap, foot)"
    assert legs[0]["retrieved_at"] is not None
    assert legs[1]["distance_km"] == 0.8
    assert legs[1]["duration_minutes"] == 10.0

    # Le second appel utilise le cache : une seule requête réseau au total.
    cached = routing.route_path(_points(), "foot")
    assert len(calls) == 1
    assert cached == legs


def test_route_path_uses_mode_specific_profiles(monkeypatch):
    settings = _settings(
        monkeypatch,
        routing_foot_url="https://routing.example.test/foot",
        routing_bike_url="https://routing.example.test/bike",
        routing_car_url="https://routing.example.test/car",
    )
    urls: list[str] = []

    def fake_get(url, **kwargs):
        urls.append(url)
        return FakeRoutingResponse(
            {
                "code": "Ok",
                "routes": [
                    {
                        "legs": [
                            {"distance": 1500.0, "duration": 300.0},
                            {"distance": 1200.0, "duration": 240.0},
                        ]
                    }
                ],
            }
        )

    monkeypatch.setattr(routing.httpx, "get", fake_get)
    assert settings.default_travel_mode == "foot"
    routing.route_path(_points(), "foot")
    routing.route_path(_points(), "bike")
    routing.route_path(_points(), "car")
    assert "/routed-foot/" not in urls[0]
    assert urls[0].startswith("https://routing.example.test/foot/route/v1/foot/")
    assert urls[1].startswith("https://routing.example.test/bike/route/v1/bike/")
    assert urls[2].startswith("https://routing.example.test/car/route/v1/driving/")


def test_build_directions_url_uses_osm_conventions_and_mode_engines():
    points = _points()
    assert routing.build_directions_url(points, "foot") == (
        "https://www.openstreetmap.org/directions"
        "?engine=fossgis_osrm_foot&route="
        "31.641000,-8.003000;31.632000,-7.987000;31.626000,-7.989000"
    )
    assert "engine=fossgis_osrm_bike" in routing.build_directions_url(points, "bike")
    assert "engine=fossgis_osrm_car" in routing.build_directions_url(points, "car")
    assert routing.build_directions_url(points[:2], "foot") == (
        "https://www.openstreetmap.org/directions"
        "?engine=fossgis_osrm_foot&route=31.641000,-8.003000;31.632000,-7.987000"
    )
    assert routing.build_directions_url(points[:1], "foot") is None
    assert routing.build_directions_url([], "foot") is None
    assert routing.build_directions_url(
        [points[0], {"name": "Sans GPS"}], "foot"
    ) is None


def test_route_path_rejects_non_finite_or_negative_metrics_and_falls_back(monkeypatch):
    _settings(monkeypatch)
    invalid_payloads = [
        {"distance": float("nan"), "duration": 60.0},
        {"distance": 100.0, "duration": float("inf")},
        {"distance": -1.0, "duration": 60.0},
        {"distance": True, "duration": 60.0},
        {"distance": "n/a", "duration": 60.0},
        {"distance": 100.0},
    ]
    for payload in invalid_payloads:
        routing.reset_routing_state()
        monkeypatch.setattr(
            routing.httpx,
            "get",
            lambda *args, _payload=payload, **kwargs: FakeRoutingResponse(
                {"code": "Ok", "routes": [{"legs": [_payload, _payload]}]}
            ),
        )
        legs = routing.route_path(_points(), "foot")
        assert len(legs) == 2
        assert all(leg["is_estimate"] is True for leg in legs)
        assert all(leg["status"] == "fallback" for leg in legs)
        assert all(leg["source"] == "haversine-estimate" for leg in legs)
        assert all(leg["source_url"] is None for leg in legs)


def test_route_path_converts_osrm_meters_and_seconds_without_drift(monkeypatch):
    _settings(monkeypatch)
    monkeypatch.setattr(
        routing.httpx,
        "get",
        lambda *args, **kwargs: FakeRoutingResponse(
            {
                "code": "Ok",
                "routes": [
                    {
                        "legs": [
                            {"distance": 2307.6, "duration": 1852.7},
                            {"distance": 0.0, "duration": 0.0},
                        ]
                    }
                ],
            }
        ),
    )

    legs = routing.route_path(_points(), "foot")

    assert legs[0]["distance_km"] == 2.308
    assert legs[0]["duration_minutes"] == 30.9
    assert legs[1]["distance_km"] == 0.0
    assert legs[1]["duration_minutes"] == 0.0


def test_route_path_falls_back_to_explicit_estimate_and_breaks_circuit(monkeypatch):
    _settings(monkeypatch, routing_cooldown_seconds=60.0)
    calls = []

    def failing_get(url, **kwargs):
        calls.append(url)
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(routing.httpx, "get", failing_get)

    legs = routing.route_path(_points(), "foot")

    assert len(legs) == 2
    assert all(leg["is_estimate"] is True for leg in legs)
    assert all(leg["status"] == "fallback" for leg in legs)
    assert all(leg["source"] == "haversine-estimate" for leg in legs)
    assert all(leg["source_url"] is None for leg in legs)
    assert all(leg["distance_km"] > 0 for leg in legs)
    assert all(leg["duration_minutes"] > 0 for leg in legs)
    assert "indisponible" in legs[0]["note"]
    assert all(leg["retrieved_at"] is not None for leg in legs)
    assert len(calls) == 1

    # Le disjoncteur évite de marteler le service pendant le cooldown.
    other_points = [
        {"name": "A", "latitude": 31.5, "longitude": -8.1},
        {"name": "B", "latitude": 31.6, "longitude": -8.0},
    ]
    second = routing.route_path(other_points, "foot")
    assert len(calls) == 1
    assert second[0]["is_estimate"] is True
    assert second[0]["status"] == "fallback"


def test_route_path_handles_invalid_payload_and_invalid_coordinates(monkeypatch):
    _settings(monkeypatch)
    monkeypatch.setattr(
        routing.httpx,
        "get",
        lambda *args, **kwargs: FakeRoutingResponse({"code": "NoRoute"}),
    )
    legs = routing.route_path(_points(), "bike")
    assert len(legs) == 2
    assert all(leg["is_estimate"] for leg in legs)

    routing.reset_routing_state()
    called = False

    def should_not_call(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("aucun appel réseau ne doit être fait")

    monkeypatch.setattr(routing.httpx, "get", should_not_call)
    invalid = routing.route_path(
        [
            {"name": "Sans GPS"},
            {"name": "Avec GPS", "latitude": 31.63, "longitude": -7.99},
        ],
        "foot",
    )
    assert called is False
    assert invalid[0]["status"] == "unavailable"
    assert invalid[0]["is_estimate"] is True
    assert invalid[0]["source"] == "unavailable"


def test_route_path_disabled_uses_estimate_without_network(monkeypatch):
    _settings(monkeypatch, routing_enabled=False)

    def should_not_call(*args, **kwargs):
        raise AssertionError("routage désactivé")

    monkeypatch.setattr(routing.httpx, "get", should_not_call)
    legs = routing.route_path(_points(), "foot")
    assert len(legs) == 2
    assert all(leg["is_estimate"] for leg in legs)
    assert all(leg["status"] == "fallback" for leg in legs)


def test_attach_travel_plan_adds_day_legs_summary_and_foot_transport_cost():
    stops_calls = []

    def fake_provider(points, mode):
        stops_calls.append(([point["name"] for point in points], mode))
        legs = []
        for origin, destination in pairwise(points):
            legs.append(
                {
                    "from_name": origin["name"],
                    "to_name": destination["name"],
                    "mode": mode,
                    "distance_km": 1.25,
                    "duration_minutes": 15.0,
                    "is_estimate": False,
                    "source": "osrm",
                    "source_name": "OSRM (OpenStreetMap)",
                    "source_url": "https://routing.example.test/route",
                    "status": "ok",
                }
            )
        return legs

    program = {
        "destination": "Marrakech",
        "currency": "MAD",
        "items": [
            {
                "day": 1,
                "places": [
                    {"name": "A", "latitude": 31.63, "longitude": -8.0},
                    {"name": "B", "latitude": 31.64, "longitude": -8.01},
                ],
                "restaurant": {"name": "R", "latitude": 31.65, "longitude": -8.02},
            },
            {
                "day": 2,
                "places": [{"name": "C", "latitude": 31.66, "longitude": -8.03}],
            },
        ],
    }

    updated = attach_travel_plan(
        program,
        mode="foot",
        currency="MAD",
        route_provider=fake_provider,
    )

    assert stops_calls == [(["A", "B", "R"], "foot")]
    day1 = updated["items"][0]
    assert [leg["to_name"] for leg in day1["travel_legs"]] == ["B", "R"]
    assert day1["travel_distance_km"] == 2.5
    assert day1["travel_duration_minutes"] == 30.0
    assert updated["items"][1]["travel_legs"] == []
    assert updated["travel_mode"] == "foot"
    assert updated["travel_summary"]["leg_count"] == 2
    assert updated["travel_summary"]["total_distance_km"] == 2.5
    assert updated["travel_summary"]["total_duration_minutes"] == 30.0
    assert updated["travel_summary"]["real_route_legs"] == 2
    assert updated["travel_summary"]["estimated_legs"] == 0
    assert updated["travel_summary"]["sources"][0]["url"] == (
        "https://routing.example.test/route"
    )
    transport = day1["transport_items"]
    assert len(transport) == 1
    assert transport[0]["category"] == "transport"
    assert transport[0]["price"] == "Gratuit"
    assert transport[0]["price_source"] == "free_mode"
    assert transport[0]["price_reliability"] == "free_mode"
    assert transport[0]["distance_km"] == 2.5

    report = calculate_planning_budget(
        "Marrakech",
        days=2,
        budget=100,
        currency="MAD",
        items=transport,
    )
    assert report["breakdown"]["transport"] == 0.0
    assert report["known_total"] == 0.0
    assert report["missing_price_items"] == []
    assert report["budget_status"] == "within_budget"


def test_attach_travel_plan_keeps_car_cost_unknown_without_official_tariff():
    def fake_provider(points, mode):
        return [
            {
                "from_name": points[0]["name"],
                "to_name": points[1]["name"],
                "mode": mode,
                "distance_km": 8.0,
                "duration_minutes": 20.0,
                "is_estimate": False,
                "source": "osrm",
                "source_name": "OSRM (OpenStreetMap)",
                "source_url": "https://routing.example.test/car",
                "status": "ok",
            }
        ]

    program = {
        "destination": "Marrakech",
        "currency": "MAD",
        "items": [
            {
                "day": 1,
                "places": [
                    {"name": "A", "latitude": 31.63, "longitude": -8.0},
                    {"name": "B", "latitude": 31.64, "longitude": -8.01},
                ],
            }
        ],
    }
    updated = attach_travel_plan(
        program,
        mode="car",
        currency="MAD",
        route_provider=fake_provider,
    )
    item = updated["items"][0]["transport_items"][0]
    assert item["category"] == "transport"
    assert item["price"] is None
    assert item["price_source"] == "unpriced_transport"
    assert item["price_reliability"] == "unverified"
    assert "non inventé" in item["note"]
    report = calculate_planning_budget(
        "Marrakech",
        days=1,
        budget=500,
        currency="MAD",
        items=updated["items"][0]["transport_items"],
    )
    assert report["breakdown"]["transport"] == 0.0
    assert report["missing_price_items"] == [
        "Transport jour 1 : A → B (transport)"
    ]
    assert report["budget_status"] == "unverified"


def test_attach_travel_plan_applies_official_car_tariff_per_km(monkeypatch, tmp_path):
    feed = tmp_path / "tarifs.json"
    feed.write_text(
        json.dumps(
            [
                {
                    "name": "Taxi officiel Marrakech",
                    "category": "transport",
                    "destination": "Marrakech",
                    "mode": "car",
                    "unit": "per_km",
                    "price": "2",
                    "currency": "MAD",
                    "source_name": "Syndicat officiel des taxis",
                    "source_url": "https://transport.gov.ma/taxis",
                }
            ]
        ),
        encoding="utf-8",
    )
    _settings(
        monkeypatch,
        official_tariff_feeds=str(feed),
        official_tariffs_enabled=True,
    )

    def fake_provider(points, mode):
        return [
            {
                "from_name": points[0]["name"],
                "to_name": points[1]["name"],
                "mode": mode,
                "distance_km": 10.0,
                "duration_minutes": 25.0,
                "is_estimate": False,
                "source": "osrm",
                "source_name": "OSRM (OpenStreetMap)",
                "source_url": "https://routing.example.test/car",
                "status": "ok",
            }
        ]

    program = {
        "destination": "Marrakech",
        "currency": "MAD",
        "items": [
            {
                "day": 1,
                "places": [
                    {"name": "A", "latitude": 31.63, "longitude": -8.0},
                    {"name": "B", "latitude": 31.64, "longitude": -8.01},
                ],
            }
        ],
    }
    updated = attach_travel_plan(
        program,
        mode="car",
        currency="MAD",
        route_provider=fake_provider,
    )
    item = updated["items"][0]["transport_items"][0]
    assert item["price"] == "20 MAD"
    assert item["price_currency"] == "MAD"
    assert item["price_source"] == "official_tariff"
    assert item["price_source_url"] == "https://transport.gov.ma/taxis"
    assert item["price_reliability"] == "official"
    report = calculate_planning_budget(
        "Marrakech",
        days=1,
        budget=100,
        currency="MAD",
        items=updated["items"][0]["transport_items"],
    )
    assert report["known_total"] == 20.0
    assert report["breakdown"]["transport"] == 20.0
    assert report["known_items"][0]["reliability"] == "official"
    assert report["known_items"][0]["source_url"] == "https://transport.gov.ma/taxis"
