"""Configuration et accès au modèle Google Gemini."""

from typing import Any

from langchain_google_genai import ChatGoogleGenerativeAI
from loguru import logger

from backend.core.config import get_settings


def get_llm(temperature: float | None = None) -> ChatGoogleGenerativeAI:
    """Construit un client LangChain pour Gemini.

    Lève une ValueError explicite si la clé API est absente du fichier .env.
    """
    settings = get_settings()
    api_key = settings.gemini_api_key.strip()
    if not api_key:
        raise ValueError("GEMINI_API_KEY est manquante dans .env")

    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=api_key,
        temperature=settings.gemini_temperature if temperature is None else temperature,
    )


def llm_is_configured() -> bool:
    """Indique si la clé Gemini permet d'instancier le modèle."""
    return get_settings().gemini_configured


def test_llm_connection(prompt: str = "Réponds uniquement par le mot: OK") -> dict[str, Any]:
    """Teste la communication réelle avec le modèle Gemini.

    Retourne un dictionnaire structuré plutôt que de lever une exception,
    afin de pouvoir être utilisé par un diagnostic ou une route de santé.
    """
    settings = get_settings()
    if not settings.gemini_configured:
        return {
            "ok": False,
            "model": settings.gemini_model,
            "error": "GEMINI_API_KEY est manquante dans .env",
        }

    try:
        llm = get_llm()
        response = llm.invoke(prompt)
        content = response.content
        if isinstance(content, list):
            content = " ".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in content
            )
        return {
            "ok": True,
            "model": settings.gemini_model,
            "response": str(content).strip(),
        }
    except Exception as exc:  # noqa: BLE001 - diagnostic volontairement large
        logger.warning("Échec du test de connexion Gemini: {}", exc)
        return {
            "ok": False,
            "model": settings.gemini_model,
            "error": str(exc),
        }
