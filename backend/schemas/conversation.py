"""Schémas Pydantic des conversations et messages personnels."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.schemas.agent import AgentResponse
from tools.routing import normalize_routing_urls


class ConversationCreateRequest(BaseModel):
    """Création optionnelle d'une conversation avec un titre."""

    title: str | None = Field(default=None, max_length=255)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ConversationMessageRequest(BaseModel):
    """Message envoyé par l'utilisateur dans une conversation."""

    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Le message ne peut pas être vide.")
        return cleaned


class ConversationMessageResponse(BaseModel):
    """Message stocké dans une conversation."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    details: dict[str, Any] | None = None
    created_at: datetime

    @field_validator("details")
    @classmethod
    def normalize_routing_links(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        """Remplace les anciennes URL API OSRM par des liens cartographiques."""
        return normalize_routing_urls(value)


class ConversationSummaryResponse(BaseModel):
    """Résumé d'une conversation pour la barre latérale."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetailResponse(ConversationSummaryResponse):
    """Conversation complète avec ses messages."""

    messages: list[ConversationMessageResponse] = Field(default_factory=list)


class ConversationReplyResponse(BaseModel):
    """Réponse complète après l'envoi d'un message à l'agent."""

    conversation: ConversationSummaryResponse
    user_message: ConversationMessageResponse
    assistant_message: ConversationMessageResponse
    agent: AgentResponse
