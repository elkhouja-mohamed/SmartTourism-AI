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
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ai_agent.context import sanitize_history
from ai_agent.llm import get_llm, llm_is_configured
from ai_agent.state import Intent
from tools.budget import SUPPORTED_CURRENCIES, normalize_currency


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
        default=None,
        description=(
            "Devise du budget (" + ", ".join(SUPPORTED_CURRENCIES) + ")"
        ),
    )
    check_in_date: str | None = Field(default=None, description="Date d'arrivée ISO YYYY-MM-DD")
    check_out_date: str | None = Field(default=None, description="Date de départ ISO YYYY-MM-DD")
    adults: int | None = Field(default=None, ge=1, le=9, description="Nombre d'adultes pour la recherche d'hébergement")
    interests: list[str] = Field(
        default_factory=list,
        description="Centres d'intérêt : culture, histoire, plage, gastronomie...",
    )
    constraints: list[str] = Field(
        default_factory=list,
        description="Contraintes : petit budget, sans voiture, végétarien...",
    )

    @field_validator("currency")
    @classmethod
    def clean_currency(cls, value: str | None) -> str | None:
        """Ramène la devise à un code supporté ; une devise inconnue est ignorée."""
        return normalize_currency(value)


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
    Intent.ACCOMMODATIONS: [
        ("hotel", 4),
        ("hebergement", 4),
        ("auberge", 4),
        ("hostel", 4),
        ("riad", 4),
        ("camping", 4),
        ("dormir", 4),
        ("logement", 4),
        ("guest house", 4),
        ("guesthouse", 4),
        ("chambre d'hote", 4),
        ("accommodation", 4),
        ("lodging", 4),
    ],
    Intent.ACTIVITIES: [
        ("activite", 5),
        ("loisir", 4),
        ("sport", 4),
        ("excursion", 4),
        ("randonnee", 4),
        ("plongee", 4),
        ("atelier", 3),
        ("spectacle", 3),
        ("kayak", 3),
        ("surf", 3),
        ("parc d'attractions", 4),
        ("activity", 4),
        ("activities", 4),
        ("entertainment", 4),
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

_DESTINATION_STOPWORDS = _STOP_DESTINATIONS | {
    "qu'elle", "qu’elle",
    "avec", "pour", "par", "sur", "sous", "sans", "dans", "chez", "vers",
    "entre", "depuis", "pendant", "durant", "jusqu", "et", "ou", "mais",
    "puis", "donc", "car", "si", "ne", "pas", "plus", "moins", "tres",
    "très", "bien", "cher", "sympa", "proche", "loin", "centre", "ville",
    "demain", "aujourd", "hui", "week", "weekend", "jour", "jours", "nuit",
    "nuits", "semaine", "mois", "budget", "euro", "euros", "dirham",
    "dirhams", "dh", "dhs", "mad", "usd", "dollar", "dollars", "gbp",
    "livre", "livres", "pound", "pounds", "chf", "franc", "francs",
    "suisse", "suisses", "cad", "canadien", "canadiens", "restaurant",
    "restaurants", "resto", "hotel", "hotels", "hôtel", "hôtels", "riad",
    "riads", "activite", "activites", "activité", "activités", "musee",
    "musée", "musées", "monument", "monuments", "lieu", "lieux", "chose",
    "choses", "faire", "visiter", "voir", "manger", "dormir", "boire",
    "sortir", "decouvrir", "découvrir", "explorer", "voyager", "partir",
    "aller", "reserver", "réserver", "trouver", "cherche", "chercher",
    "veux", "voudrais", "aimerais", "peux", "peut", "faut", "est", "sont",
    "quoi", "que", "qui", "dont", "enfant", "enfants",
    "famille", "culture", "culturel", "culturelle", "nature", "plage",
    "gastronomie", "shopping", "aventure", "petit",
    # Verbes et formulations des questions de suivi : « m'en dire plus »,
    # « donne-moi plus de détails », « parle-moi du premier », etc. Sans ces
    # mots, l'extraction par règles prenait « Dire » ou « Donne » pour une
    # destination et écrasait la ville du contexte conversationnel.
    "dire", "dis", "dit", "donne", "donner", "donne-moi", "savoir", "explique",
    "expliquer", "parle", "parler", "decris", "décris", "decrire", "décrire",
    "montre", "montrer", "propose", "proposer", "suggere", "suggère",
    "recommande", "recommander", "detail", "détail", "details", "détails",
    "info", "infos", "information", "informations", "davantage", "autre",
    "autres", "premier", "premiere", "première", "deuxieme", "deuxième",
    "second", "seconde", "troisieme", "troisième", "dernier", "derniere",
    "dernière", "celui", "celle", "ceux", "celles", "lequel", "laquelle",
    "lesquels", "lesquelles", "quand", "pourquoi", "comment",
    "combien", "pourrais", "pourriez", "svp", "stp", "merci", "bonjour", "salut", "oui", "non",
    "aussi", "encore", "ensuite", "apres", "après", "avant", "maintenant",
    "actuel", "actuelle", "actuellement", "meme", "même", "seul", "seule",
    "tous", "toutes", "tout", "toute", "quelque", "quelques", "moi", "toi",
    "nous", "vous", "m'en", "t'en", "l'", "d'",
}


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(c for c in normalized if not unicodedata.combining(c))


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", _strip_accents(text).lower()).strip()


def _clean_destination_value(value: str) -> str | None:
    """Nettoie la destination extraite et met une casse lisible si besoin."""
    cleaned = re.sub(r"\s+", " ", value or "").strip(" \t\r\n,;:?!.-–—'\"")
    if not cleaned:
        return None
    if cleaned.islower():
        cleaned = cleaned.title()
    return cleaned


def _destination_from_candidate(candidate: str) -> str | None:
    """Extrait un nom de destination d'un groupe de mots après préposition."""
    clause = re.split(r"[?!.,;:()\[\]{}]", candidate, maxsplit=1)[0]
    tokens: list[str] = []
    for raw_token in clause.split():
        token = raw_token.strip(" \t\r\n,;:?!.-–—'\"")
        if not token:
            continue
        normalized = _strip_accents(token).lower()
        if normalized in _DESTINATION_STOPWORDS:
            break
        if not re.fullmatch(r"[\wÀ-ÿ'’-]+", token):
            break
        if any(char.isdigit() for char in token):
            break
        tokens.append(token)
        if len(tokens) >= 5:
            break
    if not tokens:
        return None
    joined = " ".join(tokens)
    if _normalize(joined) in _DESTINATION_STOPWORDS:
        return None
    return _clean_destination_value(joined)


def extract_destination_from_query(query: str) -> str | None:
    """Extrait la destination explicitement mentionnée dans la demande.

    Gère les noms capitalisés ou en minuscules, les accents et les noms
    composés (« Boumalne Dadès », « Aït Ben Haddou »). Les mots-outils
    terminent le groupe nominal pour ne pas avaler la fin de la phrase.
    """
    if not query:
        return None

    # 1. Noms propres capitalisés après une préposition de lieu.
    dest_pattern = (
        r"\b(?:destination|depuis|dans|vers|aux|pour|au|en|à|a|de)\s+"
        r"([A-ZÀ-Ý][\wÀ-ÿ'’-]+(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]+)*)"
    )
    for dest_match in re.finditer(dest_pattern, query):
        candidate = _clean_destination_value(dest_match.group(1))
        candidate_words = _normalize(candidate or "").split()
        if (
            candidate
            and _normalize(candidate) not in _STOP_DESTINATIONS
            and (
                not candidate_words
                or candidate_words[0] not in {"qu'elle", "qu’elle"}
            )
        ):
            return candidate

    # 2. Noms en minuscules ou partiellement capitalisés après préposition.
    lower_pattern = (
        r"(?=\b(?:destination|depuis|dans|vers|aux|pour|au|en|à|a|de)\s+(.+))"
    )
    for lower_match in reversed(
        list(
            re.finditer(
                lower_pattern,
                query,
                flags=re.IGNORECASE,
            )
        )
    ):
        candidate = _destination_from_candidate(lower_match.group(1))
        if candidate:
            return candidate

    # 3. Formulations sans préposition : « visiter Marrakech ».
    verb_match = re.search(
        r"\b(?:visiter|découvrir|decouvrir|explorer|voir)\s+([^?!.,;:]+)",
        query,
        flags=re.IGNORECASE,
    )
    if verb_match:
        candidate = _destination_from_candidate(verb_match.group(1))
        if candidate:
            return candidate

    # 4. Destination en tête de phrase : « Marrakech : que visiter ? ».
    # Le séparateur ne doit pas être un trait d'union collé à un mot
    # (« Donne-moi » ne doit pas être coupé en « Donne »).
    lead_match = re.match(
        r"^\s*([A-ZÀ-Ý][\wÀ-ÿ'’-]+(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]+)*)\s*"
        r"(?:[,:;?!]|\s[-–—]\s)",
        query,
    )
    if lead_match:
        candidate = _clean_destination_value(lead_match.group(1))
        if candidate and _normalize(candidate) not in _STOP_DESTINATIONS:
            return candidate

    return None


def extract_entities_from_rules(query: str) -> QueryEntities:
    """Extraction d'entités par expressions régulières et mots-clés."""
    normalized = _normalize(query)
    entities = QueryEntities()

    # Dates explicitement saisies ou formulées en ISO ; elles sont conservées
    # telles quelles pour les fournisseurs tarifaires date-dépendants.
    date_matches = re.findall(r"\b(20\d{2}-\d{2}-\d{2})\b", query)
    if len(date_matches) >= 2:
        entities.check_in_date, entities.check_out_date = date_matches[:2]
    adults_match = re.search(
        r"\b(\d{1,2})\s*(?:adultes?|personnes?|voyageurs?)\b", query, re.IGNORECASE
    )
    if adults_match:
        adults = int(adults_match.group(1))
        if 1 <= adults <= 9:
            entities.adults = adults

    destination = extract_destination_from_query(query)
    if destination:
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

    # Budget avec devise explicite (toutes les devises prises en charge)
    budget_match = re.search(
        r"(\d[\d\s.,]*)\s*(?:euros?|eur|€|mad|dhs?|dirhams?|"
        r"usd|\$|dollars?|gbp|£|pounds?|livres?|"
        r"chf|francs?\s+suisses?|cad|c\$|dollars?\s+canadiens?)",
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
        detected_currency = None
        if "€" in normalized or re.search(r"\b(?:eur|euros?)\b", normalized):
            detected_currency = "EUR"
        elif re.search(
            r"\b(?:mad|dhs?|dirhams?)\b",
            normalized,
        ):
            detected_currency = "MAD"
        elif "£" in normalized or re.search(
            r"\b(?:gbp|pounds?|livres?)\b",
            normalized,
        ):
            detected_currency = "GBP"
        elif re.search(
            r"\b(?:chf|francs?\s+suisses?)\b",
            normalized,
        ):
            detected_currency = "CHF"
        elif re.search(
            r"(?:\bcad\b|c\$|dollars?\s+canadiens?)",
            normalized,
        ):
            detected_currency = "CAD"
        elif "$" in normalized or re.search(
            r"\b(?:usd|dollars?)\b",
            normalized,
        ):
            detected_currency = "USD"
        entities.currency = detected_currency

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
- tourism_search : chercher des lieux à visiter, monuments, musées, attractions
- trip_planning : organiser un itinéraire ou un programme de séjour
- restaurants : chercher où manger, restaurants, cafés, spécialités culinaires
- accommodations : chercher un hôtel, une auberge, un camping ou un hébergement
- activities : chercher des activités culturelles, sportives ou de loisirs
- budget : estimer ou planifier un budget, connaître des prix/coûts
- general : salutation, question hors sujet ou demande trop vague

Extrais aussi les entités présentes explicitement : destination, durée en jours,
budget et devise, centres d'intérêt, contraintes.
Si la demande actuelle fait référence au contexte précédent (par exemple
« et pour 2 jours ? » ou « où manger là-bas ? »), utilise l'historique pour
résoudre la destination, la durée ou le budget implicites, sans inventer
d'informations absentes de la conversation.
Comprends le français, l'arabe et la Darija marocaine, y compris la Darija
écrite en alphabet latin. Réponds uniquement avec le schéma structuré demandé,
en français pour `reasoning`.
"""

_SIMPLE_GREETINGS = {
    "bonjour",
    "bonjours",
    "bonsoir",
    "bonsoirs",
    "salut",
    "coucou",
    "hello",
    "hi",
    "salam",
    "salam alaykoum",
    "salam alikoum",
    "السلام عليكم",
    "مرحبا",
    "bonjour comment ca va",
    "salut comment ca va",
    "hello how are you",
}


def is_simple_greeting(query: str) -> bool:
    """Évite une analyse LLM pour les salutations sans demande touristique."""
    normalized = _normalize(query).strip(" \t\r\n.,!?؟;:")
    return normalized in _SIMPLE_GREETINGS


def _merge_entities(primary: QueryEntities, fallback: QueryEntities) -> QueryEntities:
    """Complète les entités du LLM avec celles des règles.

    La destination extraite par les règles depuis la demande actuelle prime
    sur celle du LLM : cela évite qu'un historique conversationnel fasse
    réutiliser une ancienne ville lorsque l'utilisateur en mentionne une autre.
    """
    return QueryEntities(
        destination=fallback.destination or primary.destination,
        duration_days=primary.duration_days or fallback.duration_days,
        budget=primary.budget if primary.budget is not None else fallback.budget,
        currency=primary.currency or fallback.currency,
        interests=list(dict.fromkeys([*primary.interests, *fallback.interests])),
        constraints=list(dict.fromkeys([*primary.constraints, *fallback.constraints])),
        check_in_date=primary.check_in_date or fallback.check_in_date,
        check_out_date=primary.check_out_date or fallback.check_out_date,
        adults=primary.adults or fallback.adults,
    )


def _apply_history_context(
    analysis: IntentAnalysis,
    history: list[dict[str, str]],
) -> IntentAnalysis:
    """Complète les entités manquantes avec les échanges précédents.

    Sert notamment de repli déterministe (sans LLM) pour les questions de
    suivi comme « Où manger ? » après « Planifie 3 jours à Marrakech ».
    """
    if not history:
        return analysis

    entities = analysis.entities.model_copy(deep=True)
    context_destination: str | None = None
    context_duration: int | None = None
    context_budget: float | None = None
    context_currency: str | None = None
    context_interests: list[str] = []
    context_constraints: list[str] = []

    for message in reversed(history):
        if message.get("role") != "user":
            continue
        previous = extract_entities_from_rules(message.get("content", ""))
        if context_destination is None:
            context_destination = previous.destination
        if context_duration is None:
            context_duration = previous.duration_days
        if context_budget is None:
            context_budget = previous.budget
        if context_currency is None:
            context_currency = previous.currency
        for interest in reversed(previous.interests):
            if interest not in context_interests:
                context_interests.append(interest)
        for constraint in reversed(previous.constraints):
            if constraint not in context_constraints:
                context_constraints.append(constraint)
        if all(
            value is not None
            for value in (
                context_destination,
                context_duration,
                context_budget,
                context_currency,
            )
        ) and context_interests and context_constraints:
            break

    if not entities.destination and context_destination:
        entities.destination = context_destination
    if (
        entities.duration_days is None
        and context_duration is not None
        and analysis.intent in (Intent.TRIP_PLANNING, Intent.BUDGET)
    ):
        entities.duration_days = context_duration
    if (
        entities.budget is None
        and context_budget is not None
        and analysis.intent == Intent.BUDGET
    ):
        entities.budget = context_budget
        if not entities.currency and context_currency:
            entities.currency = context_currency
    if not entities.interests and context_interests:
        entities.interests = context_interests
    if not entities.constraints and context_constraints:
        entities.constraints = context_constraints

    return analysis.model_copy(update={"entities": entities})


def _analyze_with_llm(
    query: str,
    llm: BaseChatModel,
    *,
    history: list[dict[str, str]] | None = None,
) -> IntentAnalysis:
    structured_llm = llm.with_structured_output(IntentAnalysis)
    messages: list[tuple[str, str]] = [("system", _SYSTEM_PROMPT)]
    for message in sanitize_history(history, max_messages=10):
        role = "human" if message["role"] == "user" else "ai"
        messages.append((role, message["content"]))
    messages.append(("human", query))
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
    history: list[dict[str, str]] | None = None,
) -> IntentAnalysis:
    """Analyse complète d'une demande (intention + entités).

    Le LLM est réservé aux demandes ambiguës lorsqu'il est disponible ; les
    salutations et les intentions reconnues avec confiance restent déterministes.
    En cas d'erreur ou si la clé est absente, les règles prennent le relais.
    L'historique permet de résoudre les références aux messages précédents.
    """
    history = sanitize_history(history)
    rule_analysis = _apply_history_context(
        classify_intent_by_rules(query),
        history,
    )

    if not use_llm:
        return rule_analysis

    if llm is None and (
        is_simple_greeting(query) or rule_analysis.confidence >= 0.8
    ):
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
        llm_analysis = _analyze_with_llm(query, llm, history=history)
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


# ---------------------------------------------------------------------------
# Détection des demandes de modification d'itinéraire
# ---------------------------------------------------------------------------

_ORDINAL_DAYS: dict[str, int] = {
    "premier": 1,
    "premiere": 1,
    "1er": 1,
    "1ere": 1,
    "deuxieme": 2,
    "second": 2,
    "seconde": 2,
    "2e": 2,
    "2eme": 2,
    "troisieme": 3,
    "3e": 3,
    "3eme": 3,
    "quatrieme": 4,
    "4e": 4,
    "4eme": 4,
    "cinquieme": 5,
    "5e": 5,
    "5eme": 5,
    "sixieme": 6,
    "septieme": 7,
    "huitieme": 8,
    "neuvieme": 9,
    "dixieme": 10,
}

_MODIFICATION_TARGETS: dict[str, tuple[str, ...]] = {
    "restaurant": (
        "restaurant",
        "resto",
        "diner",
        "dejeuner",
        "manger",
        "brunch",
        "cafe",
        "repas",
    ),
    "accommodation": (
        "hotel",
        "hebergement",
        "auberge",
        "hostel",
        "riad",
        "camping",
        "logement",
        "guest house",
        "guesthouse",
        "chambre d'hote",
        "dormir",
    ),
    "activity": (
        "activite",
        "loisir",
        "excursion",
        "randonnee",
        "sport",
        "atelier",
        "spectacle",
        "kayak",
        "surf",
    ),
    "place": (
        "lieu",
        "visite",
        "monument",
        "musee",
        "attraction",
        "site",
        "jardin",
    ),
}

_ACTION_PATTERNS: tuple[tuple[str, str], ...] = (
    ("remove", r"\b(?:supprime|supprimer|enleve|enlever|retire|retirer|remove)\b"),
    ("add", r"\b(?:ajoute|ajouter|add)\b"),
    (
        "replace",
        r"\b(?:remplace|remplacer|change|changer|modifie|modifier|swap|replace)\b",
    ),
)

_CUISINE_PATTERNS: dict[str, str] = {
    "marocaine": "marocaine",
    "italienne": "italienne",
    "francaise": "francaise",
    "japonaise": "japonaise",
    "chinoise": "chinoise",
    "indienne": "indienne",
    "libanaise": "libanaise",
    "mexicaine": "mexicaine",
    "vegetarienne": "vegetarienne",
}


def extract_cuisine(query: str) -> str | None:
    """Détecte une cuisine explicitement demandée dans une requête."""
    normalized = _normalize(query)
    for marker, cuisine in _CUISINE_PATTERNS.items():
        # Gère les variantes masculin/féminin : marocain / marocaine.
        stem = marker.removesuffix("e")
        if stem and stem in normalized:
            return cuisine
    return None


def detect_itinerary_modification(query: str) -> dict[str, Any] | None:
    """Détecte une demande de modification ciblée d'un programme existant.

    Exemples reconnus : « Remplace le restaurant du deuxième jour »,
    « Change l'hôtel du 2e jour », « Supprime l'activité du jour 3 ».
    Retourne ``None`` si la requête ne demande pas de modification.
    """
    normalized = _normalize(query)
    action: str | None = None
    for candidate, pattern in _ACTION_PATTERNS:
        if re.search(pattern, normalized):
            action = candidate
            break
    if action is None:
        return None

    target: str | None = None
    for candidate, keywords in _MODIFICATION_TARGETS.items():
        if any(keyword in normalized for keyword in keywords):
            target = candidate
            break

    day: int | None = None
    day_match = re.search(
        r"\b(?:jour|day)\s*(?:n[°o]\s*)?(\d{1,3})\b",
        normalized,
    )
    if day_match is None:
        day_match = re.search(
            r"\b(\d{1,3})\s*(?:er|ere|e|eme)?\s*(?:jour|day)\b",
            normalized,
        )
    if day_match is not None:
        value = int(day_match.group(1))
        if 1 <= value <= 365:
            day = value
    if day is None:
        for marker, value in _ORDINAL_DAYS.items():
            if re.search(rf"\b{re.escape(marker)}\s+(?:jour|day)\b", normalized):
                day = value
                break

    # Une phrase comme « modifie mon programme » reste une demande de
    # modification, même si la cible ou le jour manquent : l'agent demandera
    # alors la précision nécessaire.
    modification_context = target is not None or day is not None or any(
        marker in normalized
        for marker in (
            "programme",
            "itineraire",
            "sejour",
            "planning",
            "voyage",
        )
    )
    if not modification_context:
        return None

    return {
        "action": action,
        "target": target,
        "day": day,
        "cuisine": extract_cuisine(query) if target == "restaurant" else None,
    }
