"""Compréhension des demandes utilisateur et détection d'intention.

Approche hybride :
1. Analyse par règles (rapide, déterministe, sans réseau) — sert aussi de
   repli en cas d'indisponibilité du LLM.
2. Analyse par LLM avec sortie structurée (Pydantic) pour capter les
   formulations libres et extraire les entités.
"""

import re
import unicodedata
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from loguru import logger
from pydantic import BaseModel, ConfigDict, Field

from ai_agent.llm import get_llm, llm_is_configured
from ai_agent.state import Intent


class QueryEntities(BaseModel):
    """Entités extraites d'une demande utilisateur."""

    model_config = ConfigDict(extra="ignore")

    destination: str | None = Field(
        default=None, description="Ville, région ou pays mentionné dans la demande"
    )
    duration_days: int | None = Field(
        default=None, ge=1, le=365, description="Durée du séjour en jours"
    )
    budget: float | None = Field(
        default=None, ge=0, description="Montant du budget mentionné"
    )
    currency: str | None = Field(
        default=None, description="Devise du budget (EUR, MAD, USD, ...)"
    )
    interests: list[str] = Field(
        default_factory=list,
        description="Centres d'intérêt : culture, histoire, plage, gastronomie...",
    )
    constraints: list[str] = Field(
        default_factory=list,
        description="Contraintes : petit budget, sans voiture, végétarien...",
    )


class IntentAnalysis(BaseModel):
    """Résultat structuré de l'analyse d'une demande."""

    model_config = ConfigDict(extra="ignore")

    intent: Intent
    confidence: float = Field(default=0.6, ge=0, le=1)
    entities: QueryEntities = Field(default_factory=QueryEntities)
    reasoning: str = Field(default="", description="Brève justification du choix")
    source: str = Field(default="rules", exclude=True)


# ---------------------------------------------------------------------------
# Analyse par règles
# ---------------------------------------------------------------------------

_INTENT_KEYWORDS: dict[Intent, list[tuple[str, int]]] = {
    Intent.RESTAURANTS: [
        ("restaurant", 4),
        ("resto", 4),
        ("manger", 3),
        ("diner", 3),
        ("dejeuner", 3),
        ("brunch", 3),
        ("cafe", 3),
        ("street food", 4),
        ("cuisine", 3),
        ("gastronomie", 3),
        ("specialite", 2),
        ("plat", 2),
        ("food", 3),
        ("eat", 3),
        ("dining", 3),
    ],
    Intent.BUDGET: [
        ("budget", 4),
        ("combien", 3),
        ("coute", 3),
        ("cout", 3),
        ("prix", 3),
        ("tarif", 3),
        ("depense", 3),
        ("cher", 2),
        ("economique", 3),
        ("pas cher", 3),
        ("how much", 3),
        ("cost", 3),
        ("price", 3),
        ("cheap", 3),
    ],
    Intent.TRIP_PLANNING: [
        ("itineraire", 4),
        ("programme", 4),
        ("planifier", 4),
        ("planifie", 4),
        ("organiser", 4),
        ("organise", 4),
        ("planning", 4),
        ("sejour", 3),
        ("voyage", 2),
        ("roadtrip", 4),
        ("itinerary", 4),
        ("plan", 2),
        ("trip", 2),
        ("jours", 2),
        ("semaine", 2),
        ("days", 2),
    ],
    Intent.TOURISM_SEARCH: [
        ("visiter", 3),
        ("voir", 3),
        ("musee", 3),
        ("monument", 3),
        ("attraction", 3),
        ("activite", 3),
        ("choses a faire", 4),
        ("que faire", 4),
        ("que voir", 4),
        ("decouvrir", 3),
        ("touristique", 3),
        ("tourisme", 3),
        ("site", 2),
        ("landmark", 3),
        ("sight", 3),
        ("things to do", 4),
        ("attractions", 3),
    ],
}

_INTEREST_KEYWORDS: dict[str, list[str]] = {
    "culture": ["culture", "culturel", "musee", "musées", "histoire", "historique", "patrimoine"],
    "plage": ["plage", "plages", "mer", "balneaire", "balnéaire", "cote", "côte", "beach"],
    "gastronomie": ["gastronomie", "cuisine", "restaurant", "manger", "food"],
    "nature": ["nature", "randonnee", "randonnée", "montagne", "parc", "jardin", "lac", "desert", "désert"],
    "shopping": ["shopping", "souk", "souks", "marche", "marché", "boutique", "achats"],
    "vie nocturne": ["nocturne", "nightlife", "bar", "club", "sortie"],
    "famille": ["famille", "enfants", "familial", "kids"],
    "aventure": ["aventure", "adventure", "rafting", "surf", "escalade", "quad", "trek"],
    "architecture": ["architecture", "monument", "patrimoine", "medina", "médina"],
}

_CONSTRAINT_KEYWORDS: dict[str, list[str]] = {
    "petit budget": ["petit budget", "budget serre", "budget serré", "economique", "économique", "pas cher", "cheap"],
    "sans voiture": ["sans voiture", "sans vehicule", "sans véhicule", "a pied", "à pied"],
    "vegetarien": ["vegetarien", "végétarien", "vegetarian"],
    "halal": ["halal"],
    "sans gluten": ["sans gluten", "gluten free"],
    "accessible": ["accessible", "handicape", "handicapé", "pmr"],
    "familial": ["en famille", "avec enfants", "familial"],
}

_NUMBER_WORDS: dict[str, int] = {
    "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
    "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "quinze": 15,
}

_STOP_DESTINATIONS = {
    "je", "tu", "il", "elle", "nous", "vous", "ils", "elles", "le", "la",
    "les", "un", "une", "des", "du", "de", "mon", "ma", "mes", "ce", "cette",
    "quel", "quelle", "quels", "quelles", "comment", "combien", "pourquoi",
}


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(c for c in normalized if not unicodedata.combining(c))


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", _strip_accents(text).lower()).strip()


def extract_entities_from_rules(query: str) -> QueryEntities:
    """Extraction d'entités par expressions régulières et mots-clés."""
    normalized = _normalize(query)
    entities = QueryEntities()

    # Destination : groupe nominal capitalisé introduit par une préposition.
    dest_match = re.search(
        r"\b(?:destination|depuis|dans|vers|aux|pour|au|en|à|a)\s+"
        r"([A-ZÀ-Ý][\wÀ-ÿ'’-]+(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]+)*)",
        query,
    )
    if dest_match:
        destination = dest_match.group(1).strip()
        if _normalize(destination) not in _STOP_DESTINATIONS:
            entities.destination = destination

    # Durée en jours
    duration_match = re.search(r"(\d+)\s*(?:jours?|nuits?|days?|nights?)", normalized)
    if duration_match:
        entities.duration_days = max(1, min(365, int(duration_match.group(1))))
    else:
        word_duration = re.search(
            r"\b(un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|quinze)\s*(?:jours?|nuits?)\b",
            normalized,
        )
        if word_duration:
            entities.duration_days = _NUMBER_WORDS[word_duration.group(1)]

    # Budget avec devise
    budget_match = re.search(
        r"(\d[\d\s.,]*)\s*(?:euros?|eur|€|mad|dh|dirhams?|usd|\$|dollars?)",
        normalized,
    )
    if not budget_match:
        budget_match = re.search(
            r"(?:budget|enveloppe)\s*(?:de|d'|:)?\s*(\d[\d\s.,]*)", normalized
        )
    if budget_match:
        raw = budget_match.group(1).replace(" ", "").replace(",", ".")
        try:
            entities.budget = float(raw)
        except ValueError:
            entities.budget = None
        if "€" in normalized or "eur" in normalized or "euro" in normalized:
            entities.currency = "EUR"
        elif "mad" in normalized or "dirham" in normalized or re.search(r"\bdh\b", normalized):
            entities.currency = "MAD"
        elif "$" in normalized or "usd" in normalized or "dollar" in normalized:
            entities.currency = "USD"

    # Centres d'intérêt et contraintes
    for interest, keywords in _INTEREST_KEYWORDS.items():
        if any(keyword in normalized for keyword in keywords):
            entities.interests.append(interest)
    for constraint, keywords in _CONSTRAINT_KEYWORDS.items():
        if any(keyword in normalized for keyword in keywords):
            entities.constraints.append(constraint)

    return entities


def classify_intent_by_rules(query: str) -> IntentAnalysis:
    """Classification d'intention par score de mots-clés."""
    normalized = _normalize(query)
    scores: dict[Intent, int] = {}

    for intent, keywords in _INTENT_KEYWORDS.items():
        score = sum(weight for keyword, weight in keywords if keyword in normalized)
        if score:
            scores[intent] = score

    if not scores:
        return IntentAnalysis(
            intent=Intent.GENERAL,
            confidence=0.35,
            entities=extract_entities_from_rules(query),
            reasoning="Aucun mot-clé touristique reconnu par les règles.",
        )

    best_intent = max(scores, key=lambda intent: scores[intent])
    best_score = scores[best_intent]
    confidence = min(0.9, 0.45 + best_score * 0.05)
    return IntentAnalysis(
        intent=best_intent,
        confidence=round(confidence, 2),
        entities=extract_entities_from_rules(query),
        reasoning=f"Règles: score={best_score} pour {best_intent.value}.",
    )


# ---------------------------------------------------------------------------
# Analyse par LLM structuré
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """Tu es le module de compréhension d'un agent touristique.
Analyse la demande de l'utilisateur et classe-la dans UNE intention parmi :
- tourism_search : chercher des lieux à visiter, monuments, musées, activités
- trip_planning : organiser un itinéraire ou un programme de séjour
- restaurants : chercher où manger, restaurants, cafés, spécialités culinaires
- budget : estimer ou planifier un budget, connaître des prix/coûts
- general : salutation, question hors sujet ou demande trop vague

Extrais aussi les entités présentes explicitement : destination, durée en jours,
budget et devise, centres d'intérêt, contraintes.
Réponds uniquement avec le schéma structuré demandé, en français pour `reasoning`.
"""


def _merge_entities(primary: QueryEntities, fallback: QueryEntities) -> QueryEntities:
    """Complète les entités du LLM avec celles des règles."""
    return QueryEntities(
        destination=primary.destination or fallback.destination,
        duration_days=primary.duration_days or fallback.duration_days,
        budget=primary.budget if primary.budget is not None else fallback.budget,
        currency=primary.currency or fallback.currency,
        interests=list(dict.fromkeys([*primary.interests, *fallback.interests])),
        constraints=list(dict.fromkeys([*primary.constraints, *fallback.constraints])),
    )


def _analyze_with_llm(query: str, llm: BaseChatModel) -> IntentAnalysis:
    structured_llm = llm.with_structured_output(IntentAnalysis)
    messages = [("system", _SYSTEM_PROMPT), ("human", query)]
    result = structured_llm.invoke(messages)
    if isinstance(result, dict):
        result = IntentAnalysis(**result)
    if not isinstance(result, IntentAnalysis):
        raise TypeError("Le LLM n'a pas retourné une analyse structurée valide.")
    result.source = "llm"
    return result


def analyze_query(
    query: str,
    llm: BaseChatModel | None = None,
    *,
    use_llm: bool = True,
) -> IntentAnalysis:
    """Analyse complète d'une demande (intention + entités).

    Le LLM est utilisé lorsqu'il est disponible ; en cas d'erreur ou si la clé
    est absente, l'analyse par règles prend automatiquement le relais.
    """
    rule_analysis = classify_intent_by_rules(query)

    if not use_llm:
        return rule_analysis

    if llm is None:
        if not llm_is_configured():
            return rule_analysis
        try:
            llm = get_llm(temperature=0)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Impossible d'initialiser le LLM: {}", exc)
            return rule_analysis

    try:
        llm_analysis = _analyze_with_llm(query, llm)
        merged = _merge_entities(llm_analysis.entities, rule_analysis.entities)
        return IntentAnalysis(
            intent=llm_analysis.intent,
            confidence=llm_analysis.confidence,
            entities=merged,
            reasoning=llm_analysis.reasoning,
            source="llm",
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Analyse LLM en échec, repli sur les règles: {}", exc)
        return rule_analysis


def entity_dict(analysis: IntentAnalysis) -> dict[str, Any]:
    """Convertit les entités en dictionnaire sérialisable pour l'état LangGraph."""
    return analysis.entities.model_dump()
