"""Tests unitaires du moteur modulaire de planification touristique."""

import json
from itertools import pairwise

import pytest

from backend.core.config import Settings
from planner.budget import calculate_planning_budget
from planner.itinerary import (
    attach_travel_plan,
    build_itinerary,
    day_stops,
    haversine_km,
    sort_by_distance,
)
from planner.optimizer import optimize_plan
from planner.validator import validate_budget_report
from tools import tariffs


def test_nearest_neighbor_itinerary_orders_places():
    far = {"name": "Far", "latitude": 31.1, "longitude": -8.1}
    near = {"name": "Near", "latitude": 31.6, "longitude": -8.0}

    assert haversine_km(near, far) > 1.0
    ordered = sort_by_distance([far, near])
    assert [place["name"] for place in ordered] == ["Far", "Near"]


def test_build_itinerary_limits_daily_places_and_keeps_metadata():
    tourism = [
        {"name": "A", "latitude": 31.6, "longitude": -8.0, "opening_hours": "09:00-18:00"},
        {"name": "B", "latitude": 31.61, "longitude": -8.01},
        {"name": "C", "latitude": 31.62, "longitude": -8.02},
        {"name": "D", "latitude": 31.63, "longitude": -8.03},
    ]

    program = build_itinerary(
        "Marrakech",
        2,
        currency="MAD",
        budget=2000,
        tourism=tourism,
        restaurants=[{"name": "Restaurant 1", "category": "restaurant"}],
        accommodations=[{"name": "Riad 1", "category": "hotel"}],
        activities=[{"name": "Activité 1", "category": "activity"}],
    )

    assert [item["day"] for item in program["items"]] == [1, 2]
    assert len(program["items"][0]["places"]) <= 3
    assert program["items"][0]["opening_notes"] == ["09:00-18:00"]


def test_budget_breakdown_and_missing_expenses_are_explicit():
    report = calculate_planning_budget(
        "Marrakech",
        days=2,
        budget=500,
        currency="MAD",
        items=[
            {"name": "Riad", "category": "hotel", "price": "300 MAD", "source_url": "https://example.org/riad"},
            {"name": "Musée", "category": "museum", "price": None, "source_url": "https://example.org/museum"},
        ],
    )

    assert report["known_total"] == 300.0
    assert report["remaining"] is None
    assert report["breakdown"]["lodging"] == 300.0
    assert report["missing_price_items"] == ["Musée (museum)"]
    assert report["unknown_expenses"] == ["Musée"]
    assert report["remaining"] is None
    assert report["daily_estimate"] is None
    assert report["breakdown_missing"]["activities"] == 1


def test_pedagogical_estimate_uses_duration_travelers_and_keeps_source_total_separate():
    report = calculate_planning_budget(
        "Marrakech",
        days=3,
        adults=6,
        budget=2000,
        currency="MAD",
        items=[
            {"name": "Riad", "category": "hotel", "price": None},
            {"name": "Restaurant", "category": "restaurant", "price": None},
            {"name": "Musée", "category": "museum", "price": None},
            {"name": "Taxi", "category": "transport", "price": None},
            {
                "name": "Marche",
                "category": "transport",
                "price": "Gratuit",
                "price_reliability": "free_mode",
            },
        ],
    )

    estimate = report["pedagogical_estimate"]
    assert report["known_total"] == 0.0
    assert report["estimated_total"] == 0.0
    assert report["estimated_price_items"] == []
    assert estimate["assumed_total"] == 6390.0
    assert estimate["total"] == 6390.0
    assert estimate["remaining"] == -4390.0
    assert estimate["complete"] is True
    assert report["pedagogical_breakdown"] == {
        "lodging": 3000.0,
        "food": 1440.0,
        "activities": 600.0,
        "transport": 450.0,
        "other": 900.0,
    }


def test_pedagogical_estimate_converts_mad_assumptions_to_selected_currency(monkeypatch):
    monkeypatch.setattr(
        "planner.budget.convert_to_mad",
        lambda amount, currency: {
            "amount": amount * 10,
            "source_name": "Exchange source",
            "source_url": "https://rates.example/latest",
        },
    )

    report = calculate_planning_budget(
        "Marrakech",
        days=2,
        adults=2,
        budget=100,
        currency="EUR",
        items=[{"name": "Restaurant", "category": "restaurant", "price": None}],
    )

    assert report["pedagogical_estimate"]["total"] == 112.0
    assert report["pedagogical_estimate"]["remaining"] == -12.0
    assert report["pedagogical_estimate"]["exchange_source_url"] == (
        "https://rates.example/latest"
    )


def test_pedagogical_estimate_keeps_partial_balance_unavailable(monkeypatch):
    monkeypatch.setattr("planner.budget.convert_to_mad", lambda *_args: None)
    report = calculate_planning_budget(
        "Marrakech",
        days=3,
        adults=2,
        budget=1000,
        currency="EUR",
        items=[{"name": "Restaurant", "category": "restaurant", "price": None}],
    )

    assert report["pedagogical_estimate"] is None
    assert "taux de conversion vers EUR indisponible" in (
        report["pedagogical_estimate_error"]
    )


def test_estimate_includes_transport_and_other_allowances_for_unknown_expenses():
    report = calculate_planning_budget(
        "Marrakech",
        days=3,
        adults=2,
        budget=1000,
        currency="MAD",
        items=[
            {"name": "Restaurant", "category": "restaurant", "price": None},
            {"name": "Souvenir", "category": "shopping", "price": None},
        ],
    )

    assert report["pedagogical_breakdown"]["transport"] == 150.0
    assert report["pedagogical_breakdown"]["other"] == 300.0
    assert report["pedagogical_estimate"]["assumed_total"] == 1930.0
    assert report["pedagogical_estimate"]["complete"] is True
    assert report["pedagogical_estimate"]["remaining"] == -930.0


def test_budget_breakdown_categorizes_all_tool_categories():
    report = calculate_planning_budget(
        "Marrakech",
        days=3,
        budget=1000,
        currency="MAD",
        items=[
            {"name": "Dar El", "category": "accommodation", "price": "400 MAD"},
            {"name": "Chez Ali", "category": "restaurant", "price": "120 MAD"},
            {"name": "Musée", "category": "museum", "price": "50 MAD"},
            {"name": "Jardin", "category": "leisure", "price": "30 MAD"},
            {"name": "Souk", "category": "shopping", "price": "100 MAD"},
        ],
    )

    assert report["known_total"] == 700.0
    assert report["breakdown"] == {
        "lodging": 400.0,
        "food": 120.0,
        "activities": 80.0,
        "transport": 0.0,
        "other": 100.0,
    }
    assert sum(report["breakdown"].values()) == report["known_total"]
    assert report["unknown_expenses"] == []


def test_budget_breakdown_handles_parentheses_duplicates_and_category_priority():
    report = calculate_planning_budget(
        "Marrakech",
        days=2,
        budget=1000,
        currency="MAD",
        items=[
            {
                "name": "Musée (Marrakech)",
                "category": "museum",
                "price": "50 MAD",
            },
            {
                "name": "Le Jardin",
                "category": "restaurant",
                "price": "100 MAD",
            },
            {
                "name": "Le Jardin",
                "category": "leisure",
                "price": "20 MAD",
            },
            {
                "name": "Riad Café",
                "category": "restaurant",
                "price": "80 MAD",
            },
        ],
    )

    assert report["known_total"] == 250.0
    assert report["breakdown"] == {
        "lodging": 0.0,
        "food": 180.0,
        "activities": 70.0,
        "transport": 0.0,
        "other": 0.0,
    }


def test_budget_breakdown_lists_unusable_and_free_prices_consistently(monkeypatch):
    # Isole le test du taux de change réseau : le prix en EUR reste non converti.
    monkeypatch.setattr("tools.budget.convert_to_mad", lambda *_args, **_kwargs: None)
    report = calculate_planning_budget(
        "Marrakech",
        days=2,
        budget=500,
        currency="MAD",
        items=[
            {"name": "Hôtel", "category": "hotel", "price": "10-20"},
            {
                "name": "Musée",
                "category": "museum",
                "price": "20 EUR",
                "price_currency": "EUR",
            },
            {"name": "Jardin", "category": "leisure", "price": "gratuit"},
        ],
    )

    assert report["known_total"] == 0.0
    assert report["known_items"][0]["name"] == "Jardin (leisure)"
    assert report["unknown_expenses"] == ["Hôtel", "Musée"]
    assert report["missing_price_items"] == [
        "Hôtel (hotel)",
        "Musée (museum)",
    ]
    assert report["breakdown"] == {
        "lodging": 0.0,
        "food": 0.0,
        "activities": 0.0,
        "transport": 0.0,
        "other": 0.0,
    }


def test_budget_breakdown_handles_calculator_errors():
    report = calculate_planning_budget(
        "Marrakech",
        days=0,
        budget=500,
        currency="MAD",
        items=[{"name": "Riad", "category": "hotel", "price": "300 MAD"}],
    )

    assert report["status"] == "error"
    assert report["breakdown"] == {
        "lodging": 0.0,
        "food": 0.0,
        "activities": 0.0,
        "transport": 0.0,
        "other": 0.0,
    }
    assert report["unknown_expenses"] == []
    assert report["daily_estimate"] is None


@pytest.mark.parametrize(
    ("destination", "days", "budget", "currency", "items", "expected_total", "expected_remaining"),
    [
        (
            "Marrakech", 3, 300, "MAD",
            [
                {"name": "Riad", "category": "hotel", "price": "200 MAD", "price_reliability": "official", "price_source_url": "https://hotel.example/rate"},
                {"name": "Repas", "category": "restaurant", "price": "50 MAD", "price_reliability": "official", "price_source_url": "https://restaurant.example/menu"},
            ],
            250.0, 50.0,
        ),
        (
            "Paris", 2, 200, "EUR",
            [
                {"name": "Musée", "category": "museum", "price": "40 EUR", "price_reliability": "official_website", "price_source_url": "https://museum.example/tickets"},
                {"name": "Hôtel", "category": "hotel", "price": "120 EUR", "price_reliability": "estimated", "price_source_url": "https://booking.example/stay"},
            ],
            160.0, 40.0,
        ),
    ],
)
def test_budget_totals_across_destinations_and_currencies(
    destination, days, budget, currency, items, expected_total, expected_remaining
):
    report = calculate_planning_budget(
        destination,
        days=days,
        budget=budget,
        currency=currency,
        items=items,
    )

    assert report["known_total"] == expected_total
    assert report["remaining"] == expected_remaining
    assert report["daily_estimate"] == round(expected_total / days, 2)
    expected_lodging = 200.0 if currency == "MAD" else 120.0
    assert report["breakdown"]["lodging"] == expected_lodging
    assert report["currency"] == currency
    if any(item.get("price_reliability") == "estimated" for item in items):
        assert report["budget_status"] == "unverified"
        assert report["indicative_status"] == "within_budget"
        assert report["remaining_status"] == "estimated"


def test_validator_rejects_unknown_expenses_and_programmatic_overrun():
    unknown = calculate_planning_budget(
        "Marrakech", days=1, budget=100, currency="MAD",
        items=[{"name": "Visite", "category": "place", "price": None}],
    )
    unknown_validation = validate_budget_report(unknown)
    assert unknown_validation["valid"] is False

    overrun = calculate_planning_budget(
        "Marrakech", days=1, budget=100, currency="MAD",
        items=[{"name": "Hôtel", "category": "hotel", "price": "150 MAD", "source_url": "https://example.org/hotel"}],
    )
    overrun_validation = validate_budget_report(overrun)
    assert overrun_validation["valid"] is False


def test_optimizer_proposes_cheap_alternatives_for_over_budget_plan():
    program = {
        "items": [{
            "day": 1,
            "restaurant": {"name": "Restaurant cher", "price": "300 MAD"},
        }],
    }
    report = {
        "budget_status": "over_budget",
        "indicative_status": "over_budget",
    }

    result = optimize_plan(program, report)

    assert result["needed"] is True
    actions = {alternative["action"] for alternative in result["alternatives"]}
    assert "free_activities" in actions
    assert "reduce_activity_count" in actions


def test_budget_breakdown_categorizes_transport_aliases():
    report = calculate_planning_budget(
        "Marrakech",
        days=2,
        budget=1000,
        currency="MAD",
        items=[
            {"name": "Taxi aéroport", "category": "transport", "price": "120 MAD"},
            {"name": "Carburant", "category": "carburant", "price": "200 MAD"},
            {"name": "Parking", "category": "parking", "price": "30 MAD"},
            {"name": "Bus", "category": "bus", "price": "15 MAD"},
            {"name": "Train", "category": "train", "price": "40 MAD"},
        ],
    )

    assert report["known_total"] == 405.0
    assert report["breakdown"]["transport"] == 405.0
    assert sum(report["breakdown"].values()) == report["known_total"]


def test_build_itinerary_with_route_provider_attaches_travel_summary():
    calls = []

    def fake_provider(stops, mode):
        calls.append(([stop["name"] for stop in stops], mode))
        return [
            {
                "from_name": stops[0]["name"],
                "to_name": stops[1]["name"],
                "mode": mode,
                "distance_km": 1.2,
                "duration_minutes": 15.0,
                "is_estimate": False,
                "source": "osrm",
                "source_name": "OSRM (OpenStreetMap)",
                "source_url": "https://routing.example.test/route",
                "status": "ok",
            },
            {
                "from_name": stops[1]["name"],
                "to_name": stops[2]["name"],
                "mode": mode,
                "distance_km": 0.8,
                "duration_minutes": 10.0,
                "is_estimate": False,
                "source": "osrm",
                "source_name": "OSRM (OpenStreetMap)",
                "source_url": "https://routing.example.test/route",
                "status": "ok",
            },
        ]

    program = build_itinerary(
        "Marrakech",
        1,
        currency="MAD",
        budget=500,
        tourism=[
            {"name": "A", "latitude": 31.6, "longitude": -8.0},
            {"name": "B", "latitude": 31.61, "longitude": -8.01},
        ],
        restaurants=[
            {"name": "R", "latitude": 31.62, "longitude": -8.02}
        ],
        accommodations=[],
        activities=[],
        travel_mode="foot",
        route_provider=fake_provider,
    )

    day = program["items"][0]
    assert calls == [(["A", "B", "R"], "foot")]
    assert [leg["to_name"] for leg in day["travel_legs"]] == ["B", "R"]
    assert day["travel_distance_km"] == 2.0
    assert day["travel_duration_minutes"] == 25.0
    assert program["travel_mode"] == "foot"
    assert program["travel_summary"]["leg_count"] == 2
    assert program["travel_summary"]["real_route_legs"] == 2
    assert program["travel_summary"]["sources"][0]["url"] == (
        "https://routing.example.test/route"
    )
    transport = day["transport_items"]
    assert len(transport) == 1
    assert transport[0]["category"] == "transport"
    assert transport[0]["price"] == "Gratuit"
    assert transport[0]["price_reliability"] == "free_mode"


def test_validator_detects_negative_price_and_breakdown_incoherence():
    report = calculate_planning_budget(
        "Marrakech",
        days=1,
        budget=500,
        currency="MAD",
        items=[
            {
                "name": "Riad",
                "category": "hotel",
                "price": "100 MAD",
                "source_url": "https://example.org/riad",
            }
        ],
    )
    report["known_items"][0]["price"] = -10.0
    validation = validate_budget_report(report)
    assert validation["valid"] is False
    assert any("Prix négatif" in error for error in validation["errors"])

    report["known_items"][0]["price"] = 100.0
    report["breakdown"]["lodging"] = 50.0
    validation = validate_budget_report(report)
    assert validation["valid"] is False
    assert any(
        "Incohérence de ventilation" in error for error in validation["errors"]
    )

    report["breakdown"]["lodging"] = -10.0
    validation = validate_budget_report(report)
    assert validation["valid"] is False
    assert any(
        "Ventilation budgétaire négative" in error
        for error in validation["errors"]
    )


def test_validator_computes_price_traceability_and_reliability():
    official = calculate_planning_budget(
        "Marrakech",
        days=1,
        budget=500,
        currency="MAD",
        items=[
            {
                "name": "Musée officiel",
                "category": "museum",
                "price": "70 MAD",
                "price_currency": "MAD",
                "price_source": "official_feed",
                "price_source_name": "Ministère du Tourisme",
                "price_source_url": "https://tourisme.gov.ma/tarifs",
                "price_reliability": "official",
            }
        ],
    )
    official_validation = validate_budget_report(official)
    assert official_validation["valid"] is True
    trace = official_validation["price_traceability"]
    assert trace["reliability_level"] == "high"
    assert trace["official_items"] == 1
    assert trace["priced_items_with_source"] == 1

    undocumented = calculate_planning_budget(
        "Marrakech",
        days=1,
        budget=500,
        currency="MAD",
        items=[
            {
                "name": "Activité",
                "category": "activity",
                "price": "50 MAD",
                "price_currency": "MAD",
            }
        ],
    )
    undocumented_validation = validate_budget_report(undocumented)
    assert undocumented_validation["price_traceability"]["reliability_level"] == "low"
    assert any(
        "sans lien de source vérifiable" in warning
        for warning in undocumented_validation["warnings"]
    )
    assert any(
        "sans niveau de fiabilité identifié" in warning
        for warning in undocumented_validation["warnings"]
    )


def test_validator_reports_overrun_even_with_missing_prices():
    report = calculate_planning_budget(
        "Marrakech",
        days=1,
        budget=100,
        currency="MAD",
        items=[
            {
                "name": "Hôtel",
                "category": "hotel",
                "price": "150 MAD",
                "source_url": "https://example.org/hotel",
            },
            {
                "name": "Musée",
                "category": "museum",
                "price": None,
            },
        ],
    )
    validation = validate_budget_report(report)
    assert validation["valid"] is False
    assert any("dépasse le budget" in warning for warning in validation["warnings"])
    assert any(
        "dépenses inconnues présentes" in warning for warning in validation["warnings"]
    )


def test_optimizer_applies_cheapest_replacements_and_tracks_savings():
    program = {
        "destination": "Marrakech",
        "currency": "MAD",
        "travel_mode": "foot",
        "items": [
            {
                "day": 1,
                "places": [
                    {
                        "name": "Visite chère",
                        "category": "museum",
                        "latitude": 31.63,
                        "longitude": -8.0,
                        "price": "200 MAD",
                        "price_currency": "MAD",
                    }
                ],
                "restaurant": {
                    "name": "Resto cher",
                    "category": "restaurant",
                    "latitude": 31.64,
                    "longitude": -8.01,
                    "price": "300 MAD",
                    "price_currency": "MAD",
                },
                "accommodation": {
                    "name": "Riad cher",
                    "category": "hotel",
                    "latitude": 31.65,
                    "longitude": -8.02,
                    "price": "300 MAD",
                    "price_currency": "MAD",
                },
                "activity": {
                    "name": "Activité chère",
                    "category": "activity",
                    "latitude": 31.66,
                    "longitude": -8.03,
                    "price": "100 MAD",
                    "price_currency": "MAD",
                },
            }
        ],
    }
    candidates = {
        "place": [
            {
                "name": "Jardin gratuit",
                "category": "leisure",
                "latitude": 31.67,
                "longitude": -8.04,
                "price": "Gratuit",
                "price_currency": "MAD",
            }
        ],
        "restaurant": [
            {
                "name": "Resto pas cher",
                "category": "restaurant",
                "latitude": 31.68,
                "longitude": -8.05,
                "price": "50 MAD",
                "price_currency": "MAD",
            }
        ],
        "accommodation": [
            {
                "name": "Auberge",
                "category": "hostel",
                "latitude": 31.69,
                "longitude": -8.06,
                "price": "100 MAD",
                "price_currency": "MAD",
            }
        ],
        "activity": [
            {
                "name": "Balade libre",
                "category": "activity",
                "latitude": 31.70,
                "longitude": -8.07,
                "price": "Gratuit",
                "price_currency": "MAD",
            }
        ],
    }
    report = {
        "budget": 300.0,
        "budget_status": "over_budget",
        "indicative_status": "over_budget",
        "currency": "MAD",
        "known_total": 900.0,
        "known_items": [],
        "missing_price_items": [],
        "breakdown": {
            "lodging": 300.0,
            "food": 300.0,
            "activities": 300.0,
            "transport": 0.0,
            "other": 0.0,
        },
    }

    result = optimize_plan(program, report, candidates=candidates)

    assert result["needed"] is True
    assert result["applied"] is True
    assert result["before_total"] == 900.0
    assert result["after_total"] == 150.0
    assert result["estimated_savings"] == 750.0
    assert {change["slot"] for change in result["changes"]} == {
        "activity",
        "restaurant",
        "place",
        "accommodation",
    }
    assert {change["action"] for change in result["changes"]} == {"replace"}
    optimized = result["optimized_program"]
    day = optimized["items"][0]
    assert day["places"][0]["name"] == "Jardin gratuit"
    assert day["restaurant"]["name"] == "Resto pas cher"
    assert day["accommodation"]["name"] == "Auberge"
    assert day["activity"]["name"] == "Balade libre"
    assert optimized["optimization_history"][-1]["trigger"] == "budget_exceeded"
    assert optimized["optimization_history"][-1]["after_total"] == 150.0
    assert optimized["travel_summary"]["mode"] == "foot"


def test_optimizer_triggers_on_known_overrun_of_unverified_report():
    program = {
        "destination": "Marrakech",
        "currency": "MAD",
        "items": [
            {
                "day": 1,
                "activity": {
                    "name": "Activité chère",
                    "category": "activity",
                    "price": "100 MAD",
                    "price_currency": "MAD",
                },
            }
        ],
    }
    report = {
        "budget": 50.0,
        "budget_status": "unverified",
        "indicative_status": "within_budget",
        "currency": "MAD",
        "known_total": 100.0,
        "known_items": [],
        "missing_price_items": ["Autre dépense sans prix"],
        "breakdown": {
            "lodging": 0.0,
            "food": 0.0,
            "activities": 100.0,
            "transport": 0.0,
            "other": 0.0,
        },
    }
    candidates = {
        "activity": [
            {
                "name": "Balade libre",
                "category": "activity",
                "price": "Gratuit",
                "price_currency": "MAD",
            }
        ]
    }

    result = optimize_plan(program, report, candidates=candidates)

    assert result["applied"] is True
    assert result["after_total"] == 0.0
    assert result["estimated_savings"] == 100.0
    assert result["changes"][0]["action"] == "replace"
    assert result["optimized_program"]["items"][0]["activity"]["name"] == "Balade libre"

    not_over = optimize_plan(
        program,
        {
            **report,
            "known_total": 40.0,
            "budget_status": "unverified",
            "indicative_status": "within_budget",
        },
        candidates=candidates,
    )
    assert not_over["needed"] is False
    assert not_over["applied"] is False

    informative_only = optimize_plan(
        program,
        report,
        candidates=candidates,
        apply_changes=False,
    )
    assert informative_only["needed"] is True
    assert informative_only["applied"] is False
    assert informative_only["changes"] == []
    assert informative_only["optimized_program"] is None


def test_build_itinerary_allocates_unique_places_and_nearest_slots():
    tourism = [
        {"name": "P1", "latitude": 31.60, "longitude": -8.00, "opening_hours": "09:00"},
        {"name": "P2", "latitude": 31.61, "longitude": -8.00},
        {"name": "P3", "latitude": 31.62, "longitude": -8.00},
        {"name": "P4", "latitude": 31.63, "longitude": -8.00},
        {"name": "P5", "latitude": 31.64, "longitude": -8.00},
    ]
    restaurants = [
        {"name": "R1", "latitude": 31.60, "longitude": -8.00},
        {"name": "R2", "latitude": 31.70, "longitude": -8.00},
        {"name": "R3", "latitude": 31.61, "longitude": -8.00},
    ]
    accommodations = [
        {"name": "H1", "latitude": 31.60, "longitude": -8.00},
        {"name": "H2", "latitude": 31.70, "longitude": -8.00},
        {"name": "H3", "latitude": 31.61, "longitude": -8.00},
    ]
    activities = [
        {"name": "A1", "latitude": 31.60, "longitude": -8.00},
        {"name": "A2", "latitude": 31.70, "longitude": -8.00},
        {"name": "A3", "latitude": 31.61, "longitude": -8.00},
    ]

    program = build_itinerary(
        "Marrakech",
        3,
        currency="mad",
        budget=1000,
        tourism=tourism,
        restaurants=restaurants,
        accommodations=accommodations,
        activities=activities,
    )

    days = program["items"]
    assert program["currency"] == "MAD"
    assert [
        place["name"] for day in days for place in day["places"]
    ] == ["P1", "P2", "P3", "P4", "P5"]
    assert all(len(day["places"]) <= 3 for day in days)
    assert [day["restaurant"]["name"] for day in days] == ["R1", "R3", "R2"]
    assert [
        day["accommodation"]["name"] for day in days
    ] == ["H1", "H3", "H2"]
    assert [day["activity"]["name"] for day in days] == ["A1", "A3", "A2"]
    assert days[0]["opening_notes"] == ["09:00"]


def test_day_stops_deduplicates_repeated_place_even_when_not_consecutive():
    gorge = {
        "name": "Gorges de Sidi Boubkere",
        "osm_type": "node",
        "osm_id": 2878481003,
        "latitude": 31.4390028,
        "longitude": -5.9886168,
    }
    day = {
        "day": 1,
        "places": [
            gorge,
            {
                "name": "Gorges du Dades",
                "osm_type": "way",
                "osm_id": 305132798,
                "latitude": 31.4432671,
                "longitude": -5.987377,
            },
        ],
        "restaurant": {
            "name": "Hotel Restaurant Adrar",
            "latitude": 31.3727028,
            "longitude": -5.9864336,
        },
        "activity": dict(
            gorge,
            name="Gorges de Sidi Boubkere (activité)",
        ),
        "accommodation": {
            "name": "Hotel Amgoune",
            "latitude": 31.3709264,
            "longitude": -5.9846565,
        },
    }

    stops = day_stops(day)

    assert [stop["name"] for stop in stops] == [
        "Gorges de Sidi Boubkere",
        "Gorges du Dades",
        "Hotel Restaurant Adrar",
        "Hotel Amgoune",
    ]
    assert len({
        (stop.get("osm_type"), stop.get("osm_id"), stop.get("name"))
        for stop in stops
    }) == len(stops)


def test_attach_travel_plan_does_not_add_return_trip_from_repeated_place():
    seen_stops: list[list[str]] = []

    def fake_provider(points, mode):
        seen_stops.append([point["name"] for point in points])
        return [
            {
                "from_name": origin["name"],
                "to_name": destination["name"],
                "mode": mode,
                "distance_km": 1.0,
                "duration_minutes": 12.0,
                "is_estimate": False,
                "source": "osrm",
                "source_url": "https://www.openstreetmap.org/directions?engine=fossgis_osrm_foot&route=31.000000,-8.000000;31.001000,-8.000000",
                "status": "ok",
            }
            for origin, destination in pairwise(points)
        ]

    program = {
        "destination": "Marrakech",
        "currency": "MAD",
        "items": [
            {
                "day": 1,
                "places": [
                    {
                        "name": "Musée",
                        "osm_type": "node",
                        "osm_id": 1,
                        "latitude": 31.60,
                        "longitude": -8.00,
                    },
                    {
                        "name": "Jardin",
                        "osm_type": "node",
                        "osm_id": 2,
                        "latitude": 31.61,
                        "longitude": -8.01,
                    },
                ],
                "activity": {
                    "name": "Visite du Musée",
                    "osm_type": "node",
                    "osm_id": 1,
                    "latitude": 31.60,
                    "longitude": -8.00,
                },
            }
        ],
    }

    updated = attach_travel_plan(
        program,
        mode="foot",
        currency="MAD",
        route_provider=fake_provider,
    )

    assert seen_stops == [["Musée", "Jardin"]]
    day = updated["items"][0]
    assert day["travel_distance_km"] == 1.0
    assert day["travel_duration_minutes"] == 12.0
    assert [(leg["from_name"], leg["to_name"]) for leg in day["travel_legs"]] == [
        ("Musée", "Jardin")
    ]


def test_build_itinerary_does_not_reuse_place_identity_in_other_slots():
    place = {
        "name": "Gorges du Dades",
        "osm_type": "way",
        "osm_id": 305132798,
        "latitude": 31.4432671,
        "longitude": -5.987377,
    }

    program = build_itinerary(
        "Boumalne Dades",
        1,
        currency="MAD",
        budget=None,
        tourism=[place],
        restaurants=[
            {
                "name": "Restaurant des Gorges",
                "latitude": 31.44,
                "longitude": -5.98,
            }
        ],
        accommodations=[],
        activities=[dict(place, name="Randonnée Gorges du Dades")],
    )

    day = program["items"][0]
    assert [item["name"] for item in day["places"]] == ["Gorges du Dades"]
    assert day["restaurant"]["name"] == "Restaurant des Gorges"
    assert day["activity"] is None


def test_build_itinerary_never_recycles_places_or_slots():
    program = build_itinerary(
        "Marrakech",
        4,
        currency="MAD",
        budget=None,
        tourism=[
            {"name": "P1", "latitude": 31.60, "longitude": -8.00},
            {"name": "P2", "latitude": 31.61, "longitude": -8.00},
        ],
        restaurants=[{"name": "R1", "latitude": 31.60, "longitude": -8.00}],
        accommodations=[{"name": "H1", "latitude": 31.60, "longitude": -8.00}],
        activities=[{"name": "A1", "latitude": 31.60, "longitude": -8.00}],
    )

    days = program["items"]
    assert [[place["name"] for place in day["places"]] for day in days] == [
        ["P1"],
        ["P2"],
        [],
        [],
    ]
    assert [
        day["restaurant"]["name"] if day["restaurant"] else None
        for day in days
    ] == ["R1", None, None, None]
    assert [
        day["accommodation"]["name"] if day["accommodation"] else None
        for day in days
    ] == ["H1", None, None, None]
    assert [
        day["activity"]["name"] if day["activity"] else None
        for day in days
    ] == ["A1", None, None, None]


def test_build_itinerary_rejects_missing_or_unsupported_currency():
    with pytest.raises(ValueError):
        build_itinerary(
            "Marrakech",
            1,
            currency="ZZZ",
            budget=None,
            tourism=[],
            restaurants=[],
            accommodations=[],
            activities=[],
        )
    with pytest.raises(ValueError):
        build_itinerary(
            "Marrakech",
            1,
            currency="",
            budget=None,
            tourism=[],
            restaurants=[],
            accommodations=[],
            activities=[],
        )


def test_optimizer_refuses_priced_changes_without_supported_currency():
    result = optimize_plan(
        {
            "destination": "Marrakech",
            "currency": "",
            "items": [
                {
                    "day": 1,
                    "restaurant": {
                        "name": "Resto cher",
                        "price": "300 MAD",
                        "price_currency": "MAD",
                    },
                }
            ],
        },
        {
            "budget": 100.0,
            "budget_status": "over_budget",
            "indicative_status": "over_budget",
            "currency": "",
            "known_total": 300.0,
        },
        candidates={
            "restaurant": [
                {
                    "name": "Resto pas cher",
                    "price": "50 MAD",
                    "price_currency": "MAD",
                }
            ]
        },
    )

    assert result["needed"] is True
    assert result["applied"] is False
    assert result["currency"] == ""
    assert "Devise" in result["error"]


def test_optimizer_recalculates_transport_cost_after_replacement(monkeypatch, tmp_path):
    feed = tmp_path / "transport.json"
    feed.write_text(
        json.dumps(
            [
                {
                    "name": "Taxi officiel",
                    "category": "transport",
                    "destination": "Marrakech",
                    "mode": "car",
                    "unit": "per_km",
                    "price": "10",
                    "currency": "MAD",
                    "source_name": "Taxi officiel",
                    "source_url": "https://transport.gov.ma/taxi",
                }
            ]
        ),
        encoding="utf-8",
    )
    settings = Settings(
        official_tariffs_enabled=True,
        official_tariff_feeds=str(feed),
    )
    monkeypatch.setattr(tariffs, "get_settings", lambda: settings)

    program = attach_travel_plan(
        {
            "destination": "Marrakech",
            "currency": "MAD",
            "travel_mode": "car",
            "items": [
                {
                    "day": 1,
                    "places": [
                        {
                            "name": "Place payante",
                            "category": "museum",
                            "latitude": 31.60,
                            "longitude": -8.00,
                            "price": "100 MAD",
                            "price_currency": "MAD",
                        }
                    ],
                    "restaurant": {
                        "name": "Resto cher",
                        "category": "restaurant",
                        "latitude": 31.60,
                        "longitude": -8.00,
                        "price": "150 MAD",
                        "price_currency": "MAD",
                    },
                    "accommodation": None,
                    "activity": None,
                }
            ],
        }
    )
    assert program["items"][0]["transport_items"][0]["price"] == "0 MAD"
    report = calculate_planning_budget(
        "Marrakech",
        days=1,
        budget=200.0,
        currency="MAD",
        items=[
            program["items"][0]["places"][0],
            program["items"][0]["restaurant"],
            program["items"][0]["transport_items"][0],
        ],
    )
    assert report["known_total"] == 250.0

    result = optimize_plan(
        program,
        report,
        candidates={
            "restaurant": [
                {
                    "name": "Resto pas cher",
                    "category": "restaurant",
                    "latitude": 31.61,
                    "longitude": -8.00,
                    "price": "50 MAD",
                    "price_currency": "MAD",
                }
            ]
        },
    )

    assert result["applied"] is True
    assert result["before_total"] == 250.0
    optimized = result["optimized_program"]
    transport_item = optimized["items"][0]["transport_items"][0]
    assert transport_item["price_source"] == "official_tariff"
    assert transport_item["price_reliability"] == "official"
    assert transport_item["price"] != "0 MAD"
    assert result["after_total"] == 165.01
    assert result["after_total"] != result["before_total"] - 100.0
    history = optimized["optimization_history"][-1]
    assert history["after_total"] == 165.01
