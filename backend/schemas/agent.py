"""Schémas Pydantic de l'API agent."""

from typing import Any

from pydantic import BaseModel, Field, field_validator

from tools.models import Place
from tools.routing import normalize_routing_urls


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
    """Réponse structurée de l'agent intelligent.

    Les champs `program`, `budget_report` et `budget_validation` exposent le
    résultat du moteur de planification afin que le frontend puisse afficher
    l'itinéraire, la carte et la ventilation budgétaire sans rejouer l'agent.
    """

    query: str
    language: str = "fr"
    intent: str
    confidence: float = 0.0
    analysis_source: str = "rules"
    entities: dict[str, Any] = Field(default_factory=dict)
    places: list[Place] = Field(default_factory=list)
    response: str
    steps: list[str] = Field(default_factory=list)

    # Résultats structurés du moteur de planification
    program: dict[str, Any] | None = None
    budget_report: dict[str, Any] | None = None
    budget_validation: dict[str, Any] | None = None
    budget_alternatives: dict[str, Any] | None = None
    modification: dict[str, Any] | None = None
    modification_result: dict[str, Any] | None = None
    tool_results: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator(
        "program",
        "budget_report",
        "budget_validation",
        "budget_alternatives",
        "modification",
        "modification_result",
    )
    @classmethod
    def normalize_routing_links(cls, value: Any) -> Any:
        """Remplace les anciennes URL API OSRM par des liens cartographiques."""
        return normalize_routing_urls(value)
