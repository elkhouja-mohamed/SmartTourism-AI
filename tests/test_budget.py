"""Tests unitaires de la normalisation des devises et du calcul budgétaire."""

from tools.budget import (
    calculate_trip_budget,
    normalize_currency,
    parse_price,
)


def test_currency_normalization_and_strict_price_parsing():
    assert normalize_currency("€") == "EUR"
    assert normalize_currency("dhs") == "MAD"
    assert normalize_currency("  mad  ") == "MAD"
    assert normalize_currency("£") == "GBP"
    assert normalize_currency("CHF") == "CHF"
    assert normalize_currency("C$") == "CAD"
    assert normalize_currency("XYZ") is None
    assert normalize_currency("") is None
    assert normalize_currency(None) is None

    assert parse_price("20", target_currency=None) == (None, None, False)
    assert parse_price("20", target_currency="MAD") == (None, None, False)
    assert parse_price("20", target_currency="ZZZ") == (None, None, False)
    assert parse_price("20 ZZZ", target_currency="MAD") == (None, None, False)
    assert parse_price(
        "20", item_currency="ZZZ", target_currency="MAD"
    ) == (None, None, False)
    assert parse_price("20 EUR", target_currency="MAD") == (20.0, "EUR", False)
    assert parse_price(
        "20", item_currency="MAD", target_currency="MAD"
    ) == (20.0, "MAD", True)
    assert parse_price(
        20, item_currency="EUR", target_currency="MAD"
    ) == (20.0, "EUR", False)
    assert parse_price("gratuit", target_currency="GBP") == (0.0, "GBP", True)


def test_calculate_trip_budget_requires_supported_currency():
    missing = calculate_trip_budget("Marrakech", days=2, budget=1000)
    assert missing.status == "error"
    assert missing.currency == ""
    assert any("obligatoire" in error for error in missing.errors)

    unsupported = calculate_trip_budget(
        "Marrakech",
        days=2,
        budget=1000,
        currency="ZZZ",
    )
    assert unsupported.status == "error"
    assert unsupported.currency == ""
    assert any("non prise en charge" in error for error in unsupported.errors)

    supported = calculate_trip_budget(
        "Marrakech",
        days=1,
        budget=100,
        currency="£",
        items=[
            {
                "name": "Musée",
                "category": "museum",
                "price": "30 GBP",
            }
        ],
    )
    assert supported.status == "ok"
    assert supported.currency == "GBP"
    assert supported.known_total == 30.0
    assert supported.known_items[0]["currency"] == "GBP"


def test_missing_source_prices_do_not_generate_generic_cost_estimates():
    result = calculate_trip_budget(
        "Marrakech",
        days=4,
        budget=1000,
        currency="MAD",
        items=[
            {"name": "Hébergement", "category": "hotel", "price": None},
            {"name": "Repas", "category": "restaurant", "price": None},
        ],
    )

    assert result.indicative_estimate is None
    assert result.indicative_status is None
    assert result.budget_status == "unverified"
    assert len(result.missing_price_items) == 2

