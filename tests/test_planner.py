"""Tests unitaires du moteur modulaire de planification touristique."""

from planner.budget import calculate_planning_budget
from planner.itinerary import build_itinerary, haversine_km, sort_by_distance
from planner.optimizer import optimize_plan
from planner.validator import validate_budget_report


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
    assert report["remaining"] == 200.0
    assert report["breakdown"]["lodging"] == 300.0
    assert report["missing_price_items"] == ["Musée (museum)"]
    assert report["unknown_expenses"] == ["Musée"]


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
        "other": 0.0,
    }


def test_budget_breakdown_lists_unusable_and_free_prices_consistently():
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
        "other": 0.0,
    }
    assert report["unknown_expenses"] == []
    assert report["daily_estimate"] is None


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
