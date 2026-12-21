from frontend.components.budget_view import _percentage_shares


def test_percentage_shares_sum_to_one_hundred():
    values = {"lodging": 500.0, "food": 250.0, "activities": 150.0, "other": 100.0}

    assert _percentage_shares(values, 1000.0) == {
        "lodging": 50,
        "food": 25,
        "activities": 15,
        "other": 10,
    }


def test_percentage_shares_use_largest_remainder_for_rounding():
    values = {"lodging": 1.0, "food": 1.0, "activities": 1.0, "other": 0.0}

    shares = _percentage_shares(values, 3.0)

    assert sum(shares.values()) == 100
    assert shares == {"lodging": 34, "food": 33, "activities": 33, "other": 0}


def test_percentage_shares_are_zero_without_explicit_prices():
    values = {"lodging": 0.0, "food": 0.0, "activities": 0.0, "other": 0.0}

    assert _percentage_shares(values, 0.0) == {
        "lodging": 0,
        "food": 0,
        "activities": 0,
        "other": 0,
    }
