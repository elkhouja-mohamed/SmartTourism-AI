"""Nœuds de compréhension de la demande et de détection d'intention."""

import re
from typing import Any

from langchain_core.runnables import RunnableConfig

from ai_agent.intent import analyze_query, entity_dict
from ai_agent.nodes.helpers import get_llm_from_config
from ai_agent.state import AgentState

_FRENCH_MARKERS = {
    "je", "veux", "visiter", "que", "quoi", "ou", "où", "avec", "pour",
    "dans", "les", "des", "une", "est", "quel", "quelle", "combien", "séjour",
}
_ENGLISH_MARKERS = {
    "i", "want", "to", "visit", "what", "where", "with", "for", "the",
    "things", "trip", "how", "much", "best", "in",
}


def detect_language(query: str) -> str:
    """Détection simple de langue (fr, en, ar)."""
    if re.search(r"[\u0600-\u06FF]", query):
        return "ar"
    tokens = set(re.findall(r"[a-zà-ÿ']+", query.lower()))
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
    """Analyse l'intention et extrait les entités de la demande."""
    configurable = (config or {}).get("configurable", {})
    use_llm = configurable.get("use_llm", True)
    llm = get_llm_from_config(config)
    if llm is None:
        use_llm = False

    query = state.get("normalized_query") or state.get("query") or ""
    analysis = analyze_query(query, llm=llm, use_llm=use_llm)

    return {
        "intent": analysis.intent,
        "confidence": analysis.confidence,
        "analysis_source": analysis.source,
        "entities": entity_dict(analysis),
        "steps": [
            (
                f"Intention: {analysis.intent.value} "
                f"(confiance {analysis.confidence:.2f}, source {analysis.source})"
            )
        ],
    }
