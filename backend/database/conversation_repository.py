"""Dépôt de persistance des conversations et de leurs messages.

Toutes les lectures, modifications et suppressions filtrent par `user_id`
afin qu'un utilisateur ne puisse jamais accéder aux conversations d'un autre.
"""

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database.models import (
    ConversationMessageRecord,
    ConversationRecord,
    utc_now,
)

DEFAULT_CONVERSATION_TITLE = "Nouvelle conversation"
ALLOWED_MESSAGE_ROLES = ("user", "assistant")


def derive_title(content: str, max_length: int = 60) -> str:
    """Construit un titre court et lisible à partir du premier message."""
    text = re.sub(r"\s+", " ", (content or "").strip())
    if not text:
        return DEFAULT_CONVERSATION_TITLE
    if len(text) <= max_length:
        return text
    return text[: max_length - 1].rstrip() + "…"


def create_conversation(
    session: Session,
    *,
    user_id: int,
    title: str | None = None,
) -> ConversationRecord:
    """Crée une conversation appartenant à `user_id` (sans commit)."""
    cleaned_title = (title or "").strip() or DEFAULT_CONVERSATION_TITLE
    conversation = ConversationRecord(
        user_id=user_id,
        title=cleaned_title[:255],
    )
    session.add(conversation)
    session.flush()
    return conversation


def list_conversations(
    session: Session,
    *,
    user_id: int,
    limit: int = 100,
) -> list[ConversationRecord]:
    """Liste les conversations de l'utilisateur, les plus récentes d'abord."""
    statement = (
        select(ConversationRecord)
        .where(ConversationRecord.user_id == user_id)
        .order_by(
            ConversationRecord.updated_at.desc(),
            ConversationRecord.id.desc(),
        )
        .limit(max(1, min(int(limit), 200)))
    )
    return list(session.scalars(statement).all())


def get_conversation(
    session: Session,
    *,
    user_id: int,
    conversation_id: int,
) -> ConversationRecord | None:
    """Retourne une conversation uniquement si elle appartient à `user_id`."""
    return session.scalar(
        select(ConversationRecord).where(
            ConversationRecord.id == conversation_id,
            ConversationRecord.user_id == user_id,
        )
    )


def delete_conversation(
    session: Session,
    *,
    user_id: int,
    conversation_id: int,
) -> bool:
    """Supprime une conversation appartenant à `user_id` (sans commit)."""
    conversation = get_conversation(
        session,
        user_id=user_id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        return False
    session.delete(conversation)
    session.flush()
    return True


def list_messages(
    session: Session,
    *,
    conversation_id: int,
    limit: int = 200,
) -> list[ConversationMessageRecord]:
    """Retourne les messages d'une conversation dans l'ordre chronologique."""
    statement = (
        select(ConversationMessageRecord)
        .where(ConversationMessageRecord.conversation_id == conversation_id)
        .order_by(
            ConversationMessageRecord.created_at.desc(),
            ConversationMessageRecord.id.desc(),
        )
        .limit(max(1, min(int(limit), 500)))
    )
    return list(reversed(list(session.scalars(statement).all())))


def add_message(
    session: Session,
    conversation: ConversationRecord,
    *,
    role: str,
    content: str,
    details: dict[str, Any] | None = None,
) -> ConversationMessageRecord:
    """Ajoute un message à la conversation et met à jour son activité (sans commit)."""
    if role not in ALLOWED_MESSAGE_ROLES:
        raise ValueError(f"Rôle de message invalide: {role!r}")
    cleaned = (content or "").strip()
    if not cleaned:
        raise ValueError("Le contenu du message ne peut pas être vide.")

    if (
        role == "user"
        and conversation.title in (None, "", DEFAULT_CONVERSATION_TITLE)
    ):
        conversation.title = derive_title(cleaned)

    message = ConversationMessageRecord(
        conversation_id=conversation.id,
        role=role,
        content=cleaned,
        details=details,
    )
    conversation.updated_at = utc_now()
    session.add(message)
    session.flush()
    return message


def conversation_history(
    session: Session,
    *,
    conversation_id: int,
    limit: int = 20,
) -> list[dict[str, str]]:
    """Retourne les derniers échanges sous la forme attendue par l'agent."""
    messages = list_messages(session, conversation_id=conversation_id, limit=500)
    recent = messages[-max(1, int(limit)) :]
    return [
        {"role": message.role, "content": message.content}
        for message in recent
        if message.role in ALLOWED_MESSAGE_ROLES
    ]


def count_conversations(session: Session, *, user_id: int) -> int:
    """Compte les conversations appartenant à l'utilisateur."""
    return int(
        session.scalar(
            select(func.count())
            .select_from(ConversationRecord)
            .where(ConversationRecord.user_id == user_id)
        )
        or 0
    )


def count_messages(session: Session, *, user_id: int) -> int:
    """Compte tous les messages des conversations de l'utilisateur."""
    return int(
        session.scalar(
            select(func.count())
            .select_from(ConversationMessageRecord)
            .join(
                ConversationRecord,
                ConversationRecord.id == ConversationMessageRecord.conversation_id,
            )
            .where(ConversationRecord.user_id == user_id)
        )
        or 0
    )


def latest_plan_message(
    session: Session,
    *,
    user_id: int,
    scan_limit: int = 50,
) -> ConversationMessageRecord | None:
    """Retourne le message assistant le plus récent contenant un programme.

    Le filtre est appliqué en Python pour rester portable entre SQLite et
    PostgreSQL (les détails sont stockés en JSON).
    """
    statement = (
        select(ConversationMessageRecord)
        .join(
            ConversationRecord,
            ConversationRecord.id == ConversationMessageRecord.conversation_id,
        )
        .where(
            ConversationRecord.user_id == user_id,
            ConversationMessageRecord.role == "assistant",
            ConversationMessageRecord.details.is_not(None),
        )
        .order_by(
            ConversationMessageRecord.created_at.desc(),
            ConversationMessageRecord.id.desc(),
        )
        .limit(max(1, int(scan_limit)))
    )
    for message in session.scalars(statement).all():
        details = message.details or {}
        if isinstance(details, dict) and isinstance(details.get("program"), dict):
            return message
    return None

