from types import SimpleNamespace

from tools import tavily_search
from tools.budget import calculate_trip_budget
from tools.tavily_search import _save_persistent_cache as save_persistent_cache


def test_query_is_dynamic_for_preferences_dates_and_currency():
    query = tavily_search.build_tourism_price_query(
        "accommodations",
        "Paris",
        place_names=["Hôtel Exemple"],
        preferences="calme, proche du centre, budget 150 EUR",
        currency="EUR",
        check_in_date="2027-01-10",
        check_out_date="2027-01-12",
        adults=2,
    )

    assert "Hôtel Exemple" in query
    assert "par nuit" in query
    assert "150 EUR" in query
    assert "2027-01-10" in query
    assert "2 adulte(s)" in query


def test_search_web_uses_bearer_api_and_caches_results(monkeypatch):
    tavily_search.reset_tavily_cache()
    persisted = []
    monkeypatch.setattr(
        tavily_search,
        "get_settings",
        lambda: SimpleNamespace(
            tavily_enabled=True,
            tavily_api_key="test-secret",
            tavily_max_results=8,
            tavily_search_depth="basic",
            tavily_timeout_seconds=2,
            tavily_cache_ttl_seconds=60,
        ),
    )
    monkeypatch.setattr(
        tavily_search,
        "save_tavily_search_cache",
        lambda cache_key, payload, max_age_seconds: persisted.append(payload),
    )
    monkeypatch.setattr(
        tavily_search,
        "_save_persistent_cache",
        save_persistent_cache,
    )
    calls = []

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": [
                    {
                        "title": "Official hotel rates",
                        "url": "https://example.test/rates?utm_source=test",
                        "content": "Rooms from 120 EUR per night.",
                        "score": 0.8,
                    },
                    {
                        "title": "Official hotel rates duplicate",
                        "url": "https://example.test/rates#rooms",
                        "content": "Duplicate page.",
                    },
                ]
            }

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setattr(tavily_search.httpx, "post", fake_post)
    first = tavily_search.search_web("hotel rates Paris")
    second = tavily_search.search_web("hotel rates Paris")

    assert first["status"] == "ok"
    assert len(first["results"]) == 1
    assert first["results"][0]["url"] == "https://example.test/rates?utm_source=test"
    assert second == first
    assert len(calls) == 1
    assert calls[0][1]["headers"]["Authorization"] == "Bearer test-secret"
    assert calls[0][1]["json"]["include_answer"] is False
    assert persisted
    assert "query" not in persisted[0]
    tavily_search.reset_tavily_cache()


def test_search_web_uses_persistent_cache_before_tavily_api(monkeypatch):
    cached = {
        "status": "ok",
        "query": "billets musée Rabat",
        "retrieved_at": "2026-12-25T12:00:00+00:00",
        "results": [
            {
                "title": "Tarifs du musée",
                "url": "https://museum.example/tickets",
                "content": "Billet 80 MAD.",
            }
        ],
        "errors": [],
    }
    monkeypatch.setattr(
        tavily_search,
        "get_settings",
        lambda: SimpleNamespace(
            tavily_enabled=False,
            tavily_api_key="",
            tavily_cache_ttl_seconds=60,
        ),
    )
    monkeypatch.setattr(
        tavily_search,
        "_load_persistent_cache",
        lambda cache_key, ttl: cached,
    )
    monkeypatch.setattr(
        tavily_search.httpx,
        "post",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("Tavily must not be called on a PostgreSQL cache hit")
        ),
    )

    result = tavily_search.search_web("billets musée Rabat")

    assert result == cached


def test_tavily_price_is_attached_only_to_exact_place_and_stays_unverified(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "retrieved_at": "2026-12-25T12:00:00+00:00",
            "results": [
                {
                    "title": "Musée des Arts — billets",
                    "url": "https://museum.example/tickets",
                    "content": "Admission ticket costs 80 MAD per visitor.",
                },
                {
                    "title": "Autre musée",
                    "url": "https://other.example/tickets",
                    "content": "Admission ticket costs 50 MAD per visitor.",
                },
            ],
        },
    )
    places = [
        {"name": "Musée des Arts", "category": "museum", "latitude": 1, "longitude": 2},
        {"name": "Musée Sans Source", "category": "museum", "latitude": 1, "longitude": 2},
    ]

    result = tavily_search.enrich_places_with_tavily(
        places,
        category="tourism",
        destination="Rabat",
        currency="MAD",
    )

    assert result["enriched_places"] == 1
    assert places[0]["price"] == "80 MAD"
    assert places[0]["price_reliability"] == "unverified"
    assert places[0]["price_validation_status"] == "single_source_unverified"
    assert places[0]["price_source_url"] == "https://museum.example/tickets"
    assert places[1].get("price") is None


def test_price_matches_name_when_source_omits_filler_word_without_matching_similar_place(
    monkeypatch,
):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "retrieved_at": "2026-12-25T12:00:00+00:00",
            "results": [
                {
                    "title": "Billets Jardin Majorelle",
                    "url": "https://majorelle.example/tickets",
                    "content": "Prix d'entrée : 80 MAD par visiteur.",
                }
            ],
        },
    )
    places = [
        {"name": "Jardin de Majorelle"},
        {"name": "Jardin d'Essai"},
    ]

    tavily_search.enrich_places_with_tavily(
        places,
        category="tourism",
        destination="Marrakech",
        currency="MAD",
    )

    assert places[0]["price"] == "80 MAD"
    assert places[0]["price_source_url"] == "https://majorelle.example/tickets"
    assert places[1].get("price") is None


def test_conflicting_tavily_prices_are_not_applied(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "results": [
                {
                    "title": "Musée des Arts ticket",
                    "url": "https://one.example/tickets",
                    "content": "Admission ticket 80 MAD per visitor.",
                },
                {
                    "title": "Musée des Arts ticket",
                    "url": "https://two.example/tickets",
                    "content": "Admission ticket 100 MAD per visitor.",
                },
            ],
        },
    )
    places = [{"name": "Musée des Arts", "category": "museum"}]

    tavily_search.enrich_places_with_tavily(
        places,
        category="tourism",
        destination="Rabat",
    )

    assert places[0].get("price") is None
    assert places[0]["price_validation_status"] == "conflicting_sources"
    assert len(places[0]["price_quote_candidates"]) == 2


def test_matching_price_from_two_domains_is_cross_checked_not_confirmed(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "results": [
                {
                    "title": "Musée des Arts ticket",
                    "url": "https://one.example/tickets",
                    "content": "Admission ticket 80 MAD per visitor.",
                },
                {
                    "title": "Musée des Arts rates",
                    "url": "https://two.example/rates",
                    "content": "Admission ticket 80 MAD per visitor.",
                },
            ],
        },
    )
    places = [{"name": "Musée des Arts", "category": "museum"}]

    tavily_search.enrich_places_with_tavily(
        places,
        category="tourism",
        destination="Rabat",
    )

    assert places[0]["price"] == "80 MAD"
    assert places[0]["price_reliability"] == "cross_checked"
    assert places[0]["price_validation_status"] == "cross_checked_not_official"


def test_price_extractor_rejects_ambiguous_price_ranges():
    result = {
        "title": "Musée des Arts entry ticket",
        "url": "https://museum.example/tickets",
        "content": "Admission tickets cost from 80 to 120 MAD per visitor.",
    }

    assert tavily_search._price_candidates(result, "tourism") == []


def test_unverified_tavily_price_is_estimated_not_confirmed_in_budget():
    result = calculate_trip_budget(
        "Rabat",
        days=1,
        budget=200,
        currency="MAD",
        items=[
            {
                "name": "Musée des Arts",
                "category": "museum",
                "price": "80 MAD",
                "price_currency": "MAD",
                "price_source": "tavily_search",
                "price_source_url": "https://museum.example/tickets",
                "price_reliability": "unverified",
                "price_validation_status": "single_source_unverified",
                "price_evidence": "Admission ticket 80 MAD per visitor.",
            }
        ],
    )

    assert result.confirmed_total == 0
    assert result.estimated_total == 80
    assert result.budget_status == "unverified"
    assert result.known_items[0]["verified"] is False
    assert result.known_items[0]["validation_status"] == "single_source_unverified"


def test_missing_tavily_key_disables_web_search_without_failing(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "get_settings",
        lambda: SimpleNamespace(tavily_enabled=True, tavily_api_key=""),
    )

    result = tavily_search.search_web("museum tickets Rabat")

    assert result["status"] == "disabled"
    assert result["results"] == []


def test_tool_executor_passes_osm_places_through_tavily_enrichment(monkeypatch):
    from ai_agent.nodes import tool_executor

    monkeypatch.setattr(
        tool_executor,
        "_execute_tool_call",
        lambda tool, args, previous: {
            "tool": tool,
            "destination": args["destination"],
            "status": "ok",
            "count": 1,
            "results": [{"name": "Café Atlas", "category": "restaurant"}],
            "sources": [],
            "errors": [],
        },
    )
    seen = {}

    def fake_enrichment(places, **kwargs):
        seen["name"] = places[0]["name"]
        seen.update(kwargs)
        places[0].update(
            {
                "price": "90 MAD",
                "price_currency": "MAD",
                "price_source": "tavily_search",
                "price_source_url": "https://cafe.example/menu",
                "price_reliability": "unverified",
            }
        )
        return {"status": "ok", "results": []}

    monkeypatch.setattr(tool_executor, "enrich_places_with_tavily", fake_enrichment)
    state = tool_executor.execute_tool_node(
        {
            "query": "restaurants marocains pas chers",
            "entities": {"currency": "MAD", "constraints": ["économique"]},
            "tool_calls": [
                {
                    "tool": "search_restaurants",
                    "args": {"destination": "Marrakech", "cuisine": "marocaine"},
                }
            ],
            "tool_results": [],
        }
    )

    result = state["tool_results"][0]
    assert seen["name"] == "Café Atlas"
    assert seen["category"] == "restaurants"
    assert "pas chers" in seen["preferences"]
    assert result["results"][0]["price_reliability"] == "unverified"
    assert result["tavily_search"]["status"] == "ok"


def test_transport_quote_requires_route_endpoints_and_marks_price_unverified(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "retrieved_at": "2026-12-25T12:00:00+00:00",
            "results": [
                {
                    "title": "Taxi fare from Rabat to Salé",
                    "url": "https://transport.example/fares",
                    "content": "Taxi fare from Rabat to Salé is 40 MAD per ride.",
                },
                {
                    "title": "City transport fees",
                    "url": "https://other.example/fares",
                    "content": "Taxi fare costs 20 MAD per ride.",
                },
            ],
        },
    )
    item = {"name": "Transport jour 1 : Rabat → Salé", "category": "transport"}

    result = tavily_search.enrich_transport_item_with_tavily(
        item,
        destination="Rabat",
        mode="car",
        currency="MAD",
    )

    assert result["enriched_transport_items"] == 1
    assert item["price"] == "40 MAD"
    assert item["price_reliability"] == "unverified"
    assert item["price_source_url"] == "https://transport.example/fares"
    assert item["price_unit"] == "per_trip"
    assert item["price_quantity"] == 1


def test_cache_returns_isolated_copy_and_respects_ttl(monkeypatch):
    tavily_search.reset_tavily_cache()
    clock = [100.0]
    monkeypatch.setattr(
        tavily_search,
        "time",
        SimpleNamespace(monotonic=lambda: clock[0]),
    )
    monkeypatch.setattr(
        tavily_search,
        "get_settings",
        lambda: SimpleNamespace(
            tavily_enabled=True,
            tavily_api_key="test-secret",
            tavily_max_results=4,
            tavily_search_depth="basic",
            tavily_timeout_seconds=2,
            tavily_cache_ttl_seconds=30,
        ),
    )
    calls = []

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": [
                    {
                        "title": "Tarifs officiels",
                        "url": "https://example.test/tarifs",
                        "content": "Billet 80 MAD.",
                    }
                ]
            }

    def fake_post(url, **kwargs):
        calls.append(url)
        return Response()

    monkeypatch.setattr(tavily_search.httpx, "post", fake_post)
    first = tavily_search.search_web("billets musée")
    first["enriched_places"] = 1
    first["results"][0]["title"] = "Modifié"

    second = tavily_search.search_web("billets musée")
    assert second["results"][0]["title"] == "Tarifs officiels"
    assert "enriched_places" not in second
    assert len(calls) == 1

    clock[0] = 131.0
    third = tavily_search.search_web("billets musée")
    assert third["status"] == "ok"
    assert len(calls) == 2
    tavily_search.reset_tavily_cache()


def test_cache_evicts_oldest_entry_beyond_limit(monkeypatch):
    tavily_search.reset_tavily_cache()
    monkeypatch.setattr(tavily_search, "_CACHE_LIMIT", 2)
    monkeypatch.setattr(
        tavily_search,
        "get_settings",
        lambda: SimpleNamespace(
            tavily_enabled=True,
            tavily_api_key="test-secret",
            tavily_max_results=4,
            tavily_search_depth="basic",
            tavily_timeout_seconds=2,
            tavily_cache_ttl_seconds=60,
        ),
    )
    calls = []

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"results": [{"title": "Résultat", "url": "https://example.test/a", "content": "ok"}]}

    monkeypatch.setattr(
        tavily_search.httpx,
        "post",
        lambda url, **kwargs: (calls.append(url), Response())[1],
    )

    for query in ("requête un", "requête deux", "requête trois"):
        assert tavily_search.search_web(query)["status"] == "ok"
    assert len(tavily_search._CACHE) == 2

    assert tavily_search.search_web("requête un")["status"] == "ok"
    assert len(calls) == 4
    tavily_search.reset_tavily_cache()


def test_price_extractor_parses_thousands_and_decimals_without_partial_match():
    result = {
        "title": "Musée des Arts — billet",
        "url": "https://museum.example/tickets",
        "content": "Admission ticket: MAD 1,200 or 80,50 MAD.",
    }
    candidates = tavily_search._price_candidates(result, "tourism")

    assert {candidate["price"] for candidate in candidates} == {"1200 MAD", "80.5 MAD"}


def test_price_extractor_rejects_french_and_between_ranges():
    result = {
        "title": "Musée des Arts — billet",
        "url": "https://museum.example/tickets",
        "content": (
            "Admission ticket de 80 à 120 MAD; entre 90 et 150 MAD; billet 200 - 300 MAD."
        ),
    }

    assert tavily_search._price_candidates(result, "tourism") == []


def test_place_name_matching_requires_whole_phrase(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "results": [
                {
                    "title": "Musée Artistique de Rabat",
                    "url": "https://museum.example/infos",
                    "content": "Admission ticket 80 MAD per visitor.",
                }
            ],
        },
    )
    places = [{"name": "Musée Art", "category": "museum"}]

    result = tavily_search.enrich_places_with_tavily(
        places,
        category="tourism",
        destination="Rabat",
    )

    assert result["enriched_places"] == 0
    assert places[0].get("price") is None


def test_tavily_enrichment_does_not_overwrite_existing_price(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "results": [
                {
                    "title": "Musée des Arts tarif",
                    "url": "https://museum.example/tickets",
                    "content": "Admission ticket 80 MAD per visitor.",
                }
            ],
        },
    )
    places = [
        {
            "name": "Musée des Arts",
            "category": "museum",
            "price": "50 MAD",
            "price_currency": "MAD",
            "price_source": "official_website",
            "price_reliability": "official",
            "price_source_url": "https://official.example/tarif",
        }
    ]

    result = tavily_search.enrich_places_with_tavily(
        places,
        category="tourism",
        destination="Rabat",
    )

    assert result["enriched_places"] == 0
    assert places[0]["price"] == "50 MAD"
    assert places[0]["price_reliability"] == "official"


def test_estimated_tavily_prices_trigger_cheaper_alternative_on_over_budget():
    from planner.optimizer import optimize_plan

    expensive = {
        "name": "Resto Cher",
        "category": "restaurant",
        "price": "500 MAD",
        "price_currency": "MAD",
        "price_source": "tavily_search",
        "price_source_url": "https://cher.example/menu",
        "price_reliability": "unverified",
        "price_validation_status": "single_source_unverified",
    }
    cheaper = {
        "name": "Resto Éco",
        "category": "restaurant",
        "price": "80 MAD",
        "price_currency": "MAD",
        "price_source": "tavily_search",
        "price_source_url": "https://eco.example/menu",
        "price_reliability": "unverified",
        "price_validation_status": "single_source_unverified",
    }
    program = {
        "destination": "Rabat",
        "days": 1,
        "currency": "MAD",
        "budget": 100,
        "items": [{"day": 1, "restaurant": expensive, "places": []}],
    }
    report = calculate_trip_budget(
        "Rabat",
        days=1,
        budget=100,
        currency="MAD",
        items=[expensive],
    )

    assert report.indicative_status == "over_budget"
    alternatives = optimize_plan(
        program,
        report.as_dict() if hasattr(report, "as_dict") else report.model_dump(mode="json"),
        candidates={"restaurant": [cheaper]},
    )

    assert alternatives["applied"] is True
    assert alternatives["estimated_savings"] == 420.0
    optimized = alternatives["optimized_program"]
    assert optimized["items"][0]["restaurant"]["name"] == "Resto Éco"
    assert optimized["items"][0]["restaurant"]["price_reliability"] == "unverified"


def test_hotel_nightly_price_is_extracted_and_feeds_budget(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "retrieved_at": "2026-12-25T12:00:00+00:00",
            "results": [
                {
                    "title": "Riad Dar Souk — tarifs chambres",
                    "url": "https://riad.example/tarifs",
                    "content": (
                        "Riad Dar Souk propose une chambre double à "
                        "1 200 MAD par nuit, petit-déjeuner inclus."
                    ),
                }
            ],
        },
    )
    places = [{"name": "Riad Dar Souk", "category": "hotel"}]

    result = tavily_search.enrich_places_with_tavily(
        places,
        category="accommodations",
        destination="Marrakech",
        currency="MAD",
        check_in_date="2027-01-10",
        check_out_date="2027-01-12",
        adults=2,
    )

    assert result["enriched_places"] == 1
    assert places[0]["price"] == "1200 MAD"
    assert places[0]["price_unit"] == "per_night"
    assert places[0]["price_quantity"] == 1
    assert "par nuit" in places[0]["price_evidence"]
    assert places[0]["price_source_url"] == "https://riad.example/tarifs"
    assert places[0]["price_retrieved_at"] == "2026-12-25T12:00:00+00:00"

    report = calculate_trip_budget(
        "Marrakech",
        days=2,
        budget=2000,
        currency="MAD",
        items=[places[0]],
    )
    assert report.known_total == 1200
    assert report.estimated_total == 1200
    assert report.confirmed_total == 0
    assert report.budget_status == "unverified"


def test_restaurant_per_person_price_is_multiplied_for_adults(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "retrieved_at": "2026-12-25T12:00:00+00:00",
            "results": [
                {
                    "title": "Chez Ali Marrakech — menu et prix",
                    "url": "https://restaurant.example/menu",
                    "content": "Le menu du jour chez Chez Ali est à 85 MAD par personne.",
                }
            ],
        },
    )
    places = [{"name": "Chez Ali", "category": "restaurant"}]

    result = tavily_search.enrich_places_with_tavily(
        places,
        category="restaurants",
        destination="Marrakech",
        currency="MAD",
        adults=3,
    )

    assert result["enriched_places"] == 1
    assert places[0]["price_unit"] == "per_person"
    assert places[0]["price_quantity"] == 3

    report = calculate_trip_budget(
        "Marrakech",
        days=1,
        budget=500,
        currency="MAD",
        items=[places[0]],
    )
    assert report.known_total == 255
    assert report.estimated_total == 255
    assert report.known_items[0]["quantity"] == 3
    assert report.known_items[0]["unit_price"] == 85


def test_activity_per_person_price_is_extracted_and_factored_in_budget(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "retrieved_at": "2026-12-25T12:00:00+00:00",
            "results": [
                {
                    "title": "Quad Atlas Marrakech",
                    "url": "https://quad.example/reservation",
                    "content": (
                        "Balade en quad d'une heure dans le désert : "
                        "450 MAD par personne, réservation en ligne."
                    ),
                }
            ],
        },
    )
    places = [{"name": "Quad Atlas Marrakech", "category": "sports_centre"}]

    result = tavily_search.enrich_places_with_tavily(
        places,
        category="activities",
        destination="Marrakech",
        currency="MAD",
        adults=2,
    )

    assert result["enriched_places"] == 1
    assert places[0]["price"] == "450 MAD"
    assert places[0]["price_unit"] == "per_person"
    assert places[0]["price_quantity"] == 2

    report = calculate_trip_budget(
        "Marrakech",
        days=1,
        budget=1000,
        currency="MAD",
        items=[places[0]],
    )
    assert report.known_total == 900
    assert report.estimated_total == 900
    assert report.budget_status == "unverified"


def test_price_extractor_ignores_amounts_from_another_sentence():
    result = {
        "title": "Restaurant Atlas",
        "url": "https://restaurant.example/menu",
        "content": (
            "Le menu du jour est à 80 MAD par personne. "
            "La chambre double coûte 600 MAD par nuit."
        ),
    }

    candidates = tavily_search._price_candidates(result, "restaurants")

    assert [candidate["price"] for candidate in candidates] == ["80 MAD"]


def test_tourism_full_fare_sentence_is_recognized():
    result = {
        "title": "Musée de la Ville",
        "url": "https://museum.example/tarifs",
        "content": "Plein tarif : 70 MAD pour les adultes.",
    }

    candidates = tavily_search._price_candidates(result, "tourism")

    assert [candidate["price"] for candidate in candidates] == ["70 MAD"]


def test_tool_executor_keeps_osm_results_when_tavily_raises(monkeypatch):
    from ai_agent.nodes import tool_executor

    monkeypatch.setattr(
        tool_executor,
        "_execute_tool_call",
        lambda tool, args, previous: {
            "tool": tool,
            "destination": args["destination"],
            "status": "ok",
            "count": 1,
            "results": [{"name": "Café Atlas", "category": "restaurant"}],
            "sources": [],
            "errors": [],
        },
    )

    def broken_enrichment(*args, **kwargs):
        raise RuntimeError("Tavily indisponible")

    monkeypatch.setattr(tool_executor, "enrich_places_with_tavily", broken_enrichment)
    state = tool_executor.execute_tool_node(
        {
            "query": "restaurants à Marrakech",
            "entities": {"currency": "MAD"},
            "tool_calls": [
                {
                    "tool": "search_restaurants",
                    "args": {"destination": "Marrakech"},
                }
            ],
            "tool_results": [],
        }
    )

    result = state["tool_results"][0]
    assert result["status"] == "ok"
    assert result["results"][0]["name"] == "Café Atlas"
    assert result["tavily_search"]["status"] == "error"


def test_price_extractor_ignores_other_category_sentence_even_with_title_context():
    result = {
        "title": "Restaurant Atlas — menu et prix",
        "url": "https://restaurant.example/menu",
        "content": "La chambre double coûte 600 MAD par nuit.",
    }

    assert tavily_search._price_candidates(result, "restaurants") == []


def test_price_extractor_accepts_short_snippet_when_title_defines_category():
    result = {
        "title": "Musée de la Ville — billets",
        "url": "https://museum.example/billets",
        "content": "70 MAD.",
    }

    candidates = tavily_search._price_candidates(result, "tourism")

    assert [candidate["price"] for candidate in candidates] == ["70 MAD"]


def test_transport_per_person_price_is_multiplied_for_adults(monkeypatch):
    monkeypatch.setattr(
        tavily_search,
        "search_web",
        lambda query, **kwargs: {
            "status": "ok",
            "retrieved_at": "2026-12-25T12:00:00+00:00",
            "results": [
                {
                    "title": "Navette Rabat Salé tarifs",
                    "url": "https://navette.example/tarifs",
                    "content": (
                        "Navette Rabat Salé : le billet coûte 25 MAD par personne."
                    ),
                }
            ],
        },
    )
    item = {"name": "Transport jour 1 : Rabat → Salé", "category": "transport"}

    result = tavily_search.enrich_transport_item_with_tavily(
        item,
        destination="Rabat",
        mode="bus",
        currency="MAD",
        adults=2,
    )

    assert result["enriched_transport_items"] == 1
    assert item["price_unit"] == "per_person"
    assert item["price_quantity"] == 2

    report = calculate_trip_budget(
        "Rabat",
        days=1,
        budget=100,
        currency="MAD",
        items=[item],
    )
    assert report.known_total == 50
    assert report.estimated_total == 50
    assert report.known_items[0]["quantity"] == 2
    assert report.known_items[0]["unit_price"] == 25
