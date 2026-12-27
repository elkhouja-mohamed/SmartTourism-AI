"""Tests de la compréhension des demandes et de la détection d'intention."""

from langchain_core.messages import AIMessage

from ai_agent.intent import (
    IntentAnalysis,
    QueryEntities,
    analyze_query,
    classify_intent_by_rules,
    extract_destination_from_query,
    extract_entities_from_rules,
)
from ai_agent.nodes.understanding import detect_language
from ai_agent.state import Intent


class FakeStructuredLLM:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def invoke(self, messages):
        if self.error:
            raise self.error
        return self.result


class FakeAnalysisLLM:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def with_structured_output(self, schema):
        return FakeStructuredLLM(self.result, self.error)

    def invoke(self, messages):
        return AIMessage(content="Réponse du faux LLM")


def test_rules_detect_tourism_search():
    analysis = classify_intent_by_rules("Que visiter à Paris ?")
    assert analysis.intent == Intent.TOURISM_SEARCH
    assert analysis.source == "rules"


def test_rules_detect_trip_planning():
    analysis = classify_intent_by_rules(
        "Planifie un séjour de 3 jours à Marrakech avec un budget de 500 €"
    )
    assert analysis.intent == Intent.TRIP_PLANNING
    assert analysis.entities.destination == "Marrakech"
    assert analysis.entities.duration_days == 3
    assert analysis.entities.budget == 500.0
    assert analysis.entities.currency == "EUR"


def test_rules_detect_restaurants():
    analysis = classify_intent_by_rules("Où manger les meilleurs restaurants à Lyon ?")
    assert analysis.intent == Intent.RESTAURANTS
    assert analysis.entities.destination == "Lyon"
    assert "gastronomie" in analysis.entities.interests


def test_rules_detect_budget():
    analysis = classify_intent_by_rules("Combien coûte un voyage de 5 jours à Rome ?")
    assert analysis.intent == Intent.BUDGET
    assert analysis.entities.destination == "Rome"
    assert analysis.entities.duration_days == 5


def test_rules_detect_general_fallback():
    analysis = classify_intent_by_rules("Bonjour, qui es-tu ?")
    assert analysis.intent == Intent.GENERAL
    assert analysis.confidence < 0.5


def test_rules_extract_duration_in_words_and_constraints():
    entities = extract_entities_from_rules(
        "Un week-end de deux jours à Fès en famille avec un petit budget"
    )
    assert entities.duration_days == 2
    assert "familial" in entities.constraints
    assert "petit budget" in entities.constraints


def test_analyze_query_uses_rules_when_llm_disabled():
    analysis = analyze_query("Que visiter à Paris ?", use_llm=False)
    assert analysis.intent == Intent.TOURISM_SEARCH
    assert analysis.source == "rules"
    assert analysis.entities.destination == "Paris"


def test_analyze_query_uses_llm_and_merges_entities():
    llm_result = IntentAnalysis(
        intent=Intent.TRIP_PLANNING,
        confidence=0.95,
        entities=QueryEntities(
            destination="Lisbonne",
            duration_days=4,
            interests=["culture"],
        ),
        reasoning="Séjour à organiser",
    )
    fake_llm = FakeAnalysisLLM(result=llm_result)

    analysis = analyze_query(
        "Organise 4 jours à Lisbonne avec un petit budget",
        llm=fake_llm,
    )

    assert analysis.intent == Intent.TRIP_PLANNING
    assert analysis.source == "llm"
    assert analysis.confidence == 0.95
    assert analysis.entities.destination == "Lisbonne"
    assert analysis.entities.duration_days == 4
    assert "culture" in analysis.entities.interests
    assert "petit budget" in analysis.entities.constraints


def test_rules_follow_up_questions_do_not_invent_a_destination():
    follow_ups = [
        "Peux-tu m'en dire plus sur le Jardin Majorelle ?",
        "Donne-moi plus de détails sur le premier",
        "Et le deuxième ?",
        "Où se trouve-t-il ?",
        "Parle-moi du Palais Bahia",
    ]
    for query in follow_ups:
        assert extract_destination_from_query(query) is None, query


def test_destination_extraction_skips_introductory_clause():
    for query in (
        "Pour qu’elle soit connue de Ouarzazate",
        "Pour Qu’elle Soit Connue de Ouarzazate",
        "pour qu'elle soit connue de ouarzazate",
    ):
        assert extract_destination_from_query(query) == "Ouarzazate"


def test_rules_follow_up_keeps_previous_destination_from_history():
    analysis = analyze_query(
        "Donne-moi plus de détails sur le premier",
        use_llm=False,
        history=[
            {"role": "user", "content": "Où manger à Marrakech ?"},
            {"role": "assistant", "content": "Voici Chez Ali et Nomad."},
        ],
    )
    assert analysis.entities.destination == "Marrakech"


def test_analyze_query_falls_back_when_llm_errors():
    fake_llm = FakeAnalysisLLM(error=RuntimeError("API down"))

    analysis = analyze_query("Où manger à Lyon ?", llm=fake_llm)

    assert analysis.intent == Intent.RESTAURANTS
    assert analysis.source == "rules"
    assert analysis.entities.destination == "Lyon"


def test_analyze_query_skips_gemini_for_clear_rules_and_greetings(monkeypatch):
    from ai_agent import intent as intent_module

    monkeypatch.setattr(intent_module, "llm_is_configured", lambda: True)

    def unexpected_llm_call(**kwargs):
        raise AssertionError("Gemini should not classify a clear request")

    monkeypatch.setattr(intent_module, "get_llm", unexpected_llm_call)

    planning = analyze_query("Planifie un séjour de 3 jours à Marrakech")
    greeting = analyze_query("Bonjour !")

    assert planning.intent == Intent.TRIP_PLANNING
    assert planning.source == "rules"
    assert planning.entities.destination == "Marrakech"
    assert greeting.intent == Intent.GENERAL
    assert greeting.source == "rules"


def test_detect_language_handles_french_english_arabic_and_darija():
    assert detect_language("Bonjour, que visiter à Rabat ?") == "fr"
    assert detect_language("Where should I eat in Rabat?") == "en"
    assert detect_language("أين يمكنني زيارة المتاحف؟") == "ar"
    assert detect_language("شنو كاين فمراكش؟") == "darija"
    assert detect_language("Chno kayn f Marrakech?") == "darija"


def test_rules_detect_all_supported_currencies():
    cases = [
        ("Planifie 2 jours à Marrakech avec 500 £", "GBP"),
        ("Planifie 2 jours à Genève avec 800 CHF", "CHF"),
        ("Planifie 2 jours à Montréal avec 900 CAD", "CAD"),
        ("Planifie 2 jours à New York avec 1 000 USD", "USD"),
        ("Planifie 2 jours à Marrakech avec 1 500 DHS", "MAD"),
        ("Planifie 2 jours à Rome avec 700 €", "EUR"),
    ]
    for query, expected in cases:
        analysis = classify_intent_by_rules(query)
        assert analysis.entities.currency == expected, query
        assert analysis.entities.budget is not None, query


def test_entities_currency_is_normalized_or_dropped():
    assert QueryEntities(currency="€").currency == "EUR"
    assert QueryEntities(currency=" dhs ").currency == "MAD"
    assert QueryEntities(currency="GBP").currency == "GBP"
    assert QueryEntities(currency="XYZ").currency is None
    assert QueryEntities(currency="").currency is None
