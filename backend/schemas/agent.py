"""Schémas Pydantic de l'API agent."""

from typing import Any

from pydantic import BaseModel, Field

from tools.models import Place


class AgentRequest(BaseModel):
    """Demande envoyée à l'agent intelligent."""

    query: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Demande en langage naturel de l'utilisateur",
    )
    conversation_id: int | None = Field(
        default=None,
        ge=1,
        description="Conversation persistante existante (utilisateurs authentifiés)",
    )


class AgentResponse(BaseModel):
    """Réponse structurée de l'agent intelligent."""

    query: str
    language: str = "fr"
    intent: str
    confidence: float = 0.0
    analysis_source: str = "rules"
    entities: dict[str, Any] = Field(default_factory=dict)
    places: list[Place] = Field(default_factory=list)
    response: str
    steps: list[str] = Field(default_factory=list)
