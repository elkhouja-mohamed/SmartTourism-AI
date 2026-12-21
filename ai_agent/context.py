"""Utilitaires de gestion de l'historique conversationnel de l'agent."""

from typing import Any

_ALLOWED_ROLES = {"user", "assistant"}


def sanitize_history(
    history: list[dict[str, Any]] | None,
    *,
    max_messages: int = 20,
    max_content_length: int = 4000,
) -> list[dict[str, str]]:
    """Nettoie et borne l'historique transmis au graphe LangGraph."""
    if not history:
        return []

    cleaned: list[dict[str, str]] = []
    for item in history:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        content = str(item.get("content") or "").strip()
        if role not in _ALLOWED_ROLES or not content:
            continue
        cleaned.append(
            {
                "role": role,
                "content": content[:max_content_length],
            }
        )
    return cleaned[-max_messages:] if max_messages > 0 else []


def format_history_context(
    history: list[dict[str, str]] | None,
    *,
    max_messages: int = 8,
    max_content_length: int = 800,
) -> str:
    """Met en forme les derniers échanges pour les prompts du LLM."""
    cleaned = sanitize_history(
        history,
        max_messages=max_messages,
        max_content_length=max_content_length,
    )
    if not cleaned:
        return "Aucun échange précédent."
    lines: list[str] = []
    for message in cleaned:
        speaker = "Utilisateur" if message["role"] == "user" else "Agent"
        lines.append(f"{speaker}: {message['content']}")
    return "\n".join(lines)
