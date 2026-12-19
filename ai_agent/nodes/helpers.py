"""Utilitaires partagés par les nœuds LangGraph."""

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from loguru import logger

from ai_agent.llm import get_llm, llm_is_configured


def get_llm_from_config(config: dict[str, Any] | None) -> BaseChatModel | None:
    """Récupère le LLM injecté via la config LangGraph, sinon l'instancie.

    Permet aux tests d'injecter un faux LLM via
    `config={"configurable": {"llm": fake_llm}}` et de désactiver le LLM
    avec `{"configurable": {"use_llm": False}}`.
    """
    configurable = (config or {}).get("configurable", {})
    injected = configurable.get("llm")
    if injected is not None:
        return injected
    if configurable.get("use_llm", True) is False:
        return None
    if not llm_is_configured():
        return None
    try:
        temperature = configurable.get("temperature")
        return get_llm(temperature=temperature)
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM indisponible pour le nœud: {}", exc)
        return None


def invoke_llm_text(
    llm: BaseChatModel | None,
    system_prompt: str,
    human_prompt: str,
    fallback: str,
) -> str:
    """Appelle le LLM et retourne son texte, ou un message de repli."""
    if llm is None:
        return fallback
    try:
        response = llm.invoke([("system", system_prompt), ("human", human_prompt)])
        content = response.content
        if isinstance(content, list):
            content = " ".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in content
            )
        text = str(content).strip()
        return text or fallback
    except Exception as exc:  # noqa: BLE001
        logger.warning("Appel LLM en échec, utilisation du repli: {}", exc)
        return fallback


def format_places_context(places: list[dict[str, Any]]) -> str:
    """Met en forme une liste de lieux pour le prompt du LLM."""
    lines: list[str] = []
    for index, place in enumerate(places, start=1):
        details = [f"{index}. {place.get('name', 'Sans nom')} ({place.get('category', 'lieu')})"]
        if place.get("address"):
            details.append(f"adresse: {place['address']}")
        if place.get("cuisine"):
            details.append(f"cuisine: {place['cuisine']}")
        if place.get("website"):
            details.append(f"site: {place['website']}")
        if place.get("opening_hours"):
            details.append(f"horaires: {place['opening_hours']}")
        if place.get("latitude") is not None and place.get("longitude") is not None:
            details.append(
                f"GPS: {place['latitude']:.5f}, {place['longitude']:.5f}"
            )
        lines.append(" | ".join(details))
    return "\n".join(lines) if lines else "Aucun lieu disponible."
