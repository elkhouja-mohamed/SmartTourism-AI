"""Nœuds de compréhension de la demande et de détection d'intention."""

import re
from typing import Any

from langchain_core.runnables import RunnableConfig

from ai_agent.intent import (
    QueryEntities,
    analyze_query,
    classify_intent_by_rules,
    detect_itinerary_modification,
    entity_dict,
    is_simple_greeting,
)
from ai_agent.nodes.helpers import get_llm_from_config
from ai_agent.state import AgentState, Intent
from tools.normalization import normalize_name_key

_INTENTS_REQUIRING_DESTINATION = {
    Intent.TOURISM_SEARCH,
    Intent.TRIP_PLANNING,
    Intent.RESTAURANTS,
    Intent.ACCOMMODATIONS,
    Intent.ACTIVITIES,
    Intent.BUDGET,
}


def _previous_entities(state: AgentState) -> QueryEntities:
    raw = state.get("entities")
    if not isinstance(raw, dict):
        return QueryEntities()
    try:
        return QueryEntities(**raw)
    except Exception:  # noqa: BLE001 - état ancien/incomplet toléré
        return QueryEntities()


def _is_question_about_current_plan(query: str) -> bool:
    """Reconnaît une question/référence au plan, pas une nouvelle planification."""
    normalized = normalize_name_key(query)
    plan_reference = any(
        marker in normalized
        for marker in (
            "programme",
            "itineraire",
            "jour",
            "day",
            "sejour",
            "dans mon plan",
            "in my plan",
        )
    )
    if not plan_reference:
        return False

    # Une demande explicite de création doit continuer par le parcours normal.
    creation_request = any(
        marker in normalized
        for marker in (
            "planifie",
            "planifier",
            "organise",
            "organiser",
            "cree un programme",
            "construis un itineraire",
            "build an itinerary",
            "plan a trip",
        )
    )
    if creation_request:
        return False

    question_or_recall = "?" in query or any(
        marker in normalized
        for marker in (
            "quoi",
            "que ",
            "quel",
            "quels",
            "quelle",
            "quelles",
            "comment",
            "combien",
            "ou ",
            "pourquoi",
            "chno",
            "shno",
            "ach ",
            "wach",
            "fin ",
            "kifach",
            "ch7al",
            "montre",
            "affiche",
            "rappelle",
            "detaille",
            "tell me",
            "show me",
        )
    )
    return question_or_recall


def _merge_with_conversation_context(
    current: QueryEntities,
    previous: QueryEntities,
    program: dict[str, Any] | None,
) -> QueryEntities:
    """Fusionne les entités du tour courant avec la mémoire de la conversation.

    Les valeurs explicitement présentes dans la demande actuelle priment. Les
    informations absentes sont reprises de l'état précédent puis du programme
    mémorisé, sans jamais être inventées.
    """
    program_destination = None
    program_days = None
    program_budget = None
    program_currency = None
    if isinstance(program, dict):
        if isinstance(program.get("destination"), str):
            program_destination = program["destination"]
        try:
            if program.get("days") is not None:
                program_days = int(program["days"])
        except (TypeError, ValueError):
            program_days = None
        try:
            if program.get("budget") is not None:
                program_budget = float(program["budget"])
        except (TypeError, ValueError):
            program_budget = None
        if isinstance(program.get("currency"), str):
            program_currency = program["currency"]

    budget = current.budget if current.budget is not None else previous.budget
    if budget is None:
        budget = program_budget
    currency = current.currency or previous.currency or program_currency

    context_destination = previous.destination or program_destination
    destination_changed = bool(
        current.destination
        and context_destination
        and normalize_name_key(current.destination)
        != normalize_name_key(context_destination)
    )
    interests = list(
        dict.fromkeys(
            current.interests
            if destination_changed
            else [*current.interests, *previous.interests]
        )
    )

    return QueryEntities(
        destination=current.destination or context_destination,
        duration_days=(
            current.duration_days
            or previous.duration_days
            or program_days
        ),
        budget=budget,
        currency=currency,
        interests=interests,
        constraints=list(
            dict.fromkeys([*current.constraints, *previous.constraints])
        ),
        check_in_date=(
            current.check_in_date
            or (None if destination_changed else previous.check_in_date)
        ),
        check_out_date=(
            current.check_out_date
            or (None if destination_changed else previous.check_out_date)
        ),
        adults=current.adults or (None if destination_changed else previous.adults),
    )

_FRENCH_MARKERS = {
    "je", "veux", "visiter", "que", "quoi", "ou", "où", "avec", "pour",
    "dans", "les", "des", "une", "est", "quel", "quelle", "combien", "séjour",
}
_ENGLISH_MARKERS = {
    "i", "want", "to", "visit", "what", "where", "with", "for", "the",
    "things", "trip", "how", "much", "best", "in",
}
_DARIJA_LATIN_MARKERS = {
    "3afak",
    "bghit",
    "bghiti",
    "bghina",
    "ch7al",
    "chno",
    "chnou",
    "dyal",
    "fin",
    "kayn",
    "kayna",
    "kifach",
    "mzyan",
    "wach",
}
_DARIJA_ARABIC_MARKERS = {
    "بغيت",
    "بغيتي",
    "بغينا",
    "شنو",
    "شحال",
    "فين",
    "كيفاش",
    "واش",
    "كاين",
    "كاينة",
    "عافاك",
    "ديال",
}


def detect_language(query: str) -> str:
    """Détecte le français, l'anglais, l'arabe ou la Darija marocaine."""
    arabic_tokens = set(re.findall(r"[\u0600-\u06FF]+", query.lower()))
    if arabic_tokens:
        return "darija" if arabic_tokens & _DARIJA_ARABIC_MARKERS else "ar"
    tokens = set(re.findall(r"[a-zà-ÿ']+", query.lower()))
    if tokens & _DARIJA_LATIN_MARKERS:
        return "darija"
    french_hits = len(tokens & _FRENCH_MARKERS)
    english_hits = len(tokens & _ENGLISH_MARKERS)
    if english_hits > french_hits:
        return "en"
    return "fr"


def understand_request(state: AgentState) -> dict[str, Any]:
    """Normalise la demande et détecte la langue."""
    query = (state.get("query") or "").strip()
    normalized = re.sub(r"\s+", " ", query)
    language = detect_language(normalized)
    return {
        "query": query,
        "normalized_query": normalized,
        "language": language,
        "steps": [f"Demande comprise (langue: {language})"],
    }


def detect_intent(
    state: AgentState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Analyse l'intention, résout le contexte et détecte les modifications."""
    configurable = (config or {}).get("configurable", {})
    use_llm = configurable.get("use_llm", True)
    query = state.get("normalized_query") or state.get("query") or ""
    program = state.get("program")
    has_current_plan_context = (
        isinstance(program, dict) and _is_question_about_current_plan(query)
    )
    has_injected_llm = configurable.get("llm") is not None
    has_clear_rule_intent = classify_intent_by_rules(query).confidence >= 0.8
    if (
        is_simple_greeting(query)
        or has_current_plan_context
        or (has_clear_rule_intent and not has_injected_llm)
    ):
        use_llm = False
    llm = get_llm_from_config(config) if use_llm else None
    if llm is None:
        use_llm = False

    analysis = analyze_query(
        query,
        llm=llm,
        use_llm=use_llm,
        history=state.get("history") or [],
    )

    previous = _previous_entities(state)
    merged = _merge_with_conversation_context(
        analysis.entities,
        previous,
        program if isinstance(program, dict) else None,
    )

    modification = detect_itinerary_modification(query)
    intent = analysis.intent
    confidence = analysis.confidence
    clarification_needed = False
    clarification_reason: str | None = None
    missing_fields: list[str] = []

    if modification is not None:
        intent = Intent.TRIP_PLANNING
        confidence = max(confidence, 0.85)
        if not modification.get("target"):
            missing_fields.append("target")
        if not isinstance(program, dict) or not program.get("items"):
            clarification_needed = True
            clarification_reason = "no_program"
            missing_fields.append("programme")
        elif not modification.get("target"):
            clarification_needed = True
            clarification_reason = "missing_modification_target"
        elif modification.get("day") is None:
            clarification_needed = True
            clarification_reason = "missing_modification_day"
            missing_fields.append("jour")
        else:
            try:
                program_days = int(program.get("days") or len(program.get("items") or []))
            except (TypeError, ValueError):
                program_days = 0
            if program_days and int(modification["day"]) > program_days:
                clarification_needed = True
                clarification_reason = "modification_day_out_of_range"
                missing_fields.append("jour")
    elif isinstance(program, dict) and _is_question_about_current_plan(query):
        # Les questions sur un séjour existant vont au chat Gemini avec son
        # contexte; elles ne relancent pas les recherches/la création du plan.
        intent = Intent.GENERAL
        confidence = max(confidence, 0.85)
    elif intent in _INTENTS_REQUIRING_DESTINATION and not merged.destination:
        clarification_needed = True
        clarification_reason = "missing_destination"
        missing_fields.append("destination")

    step = (
        f"Intention: {intent.value} "
        f"(confiance {confidence:.2f}, source {analysis.source})"
    )
    if modification is not None:
        step += (
            f" — modification {modification.get('action')} "
            f"{modification.get('target') or 'programme'}"
            + (
                f" jour {modification.get('day')}"
                if modification.get("day")
                else ""
            )
        )

    return {
        "intent": intent,
        "confidence": confidence,
        "analysis_source": analysis.source,
        "entities": entity_dict(
            analysis.model_copy(update={"entities": merged})
        ),
        "modification": modification,
        "modification_result": None,
        "clarification_needed": clarification_needed,
        "clarification_reason": clarification_reason,
        "missing_fields": list(dict.fromkeys(missing_fields)),
        "steps": [step],
    }
