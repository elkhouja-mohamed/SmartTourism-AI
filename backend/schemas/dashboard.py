"""Schémas Pydantic du tableau de bord utilisateur."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from backend.schemas.auth import HistoryItemResponse, UserResponse
from backend.schemas.conversation import ConversationSummaryResponse
from tools.models import Place
from tools.routing import normalize_routing_urls


class DashboardStats(BaseModel):
    """Indicateurs agrégés de l'activité de l'utilisateur."""

    conversations: int = 0
    messages: int = 0
    history_entries: int = 0
    trip_plans: int = 0
    destinations: int = 0


class LatestPlanSummary(BaseModel):
    """Aperçu du dernier itinéraire généré."""

    conversation_id: int | None = None
    program: dict[str, Any] | None = None
    budget_report: dict[str, Any] | None = None
    budget_validation: dict[str, Any] | None = None
    places: list[Place] = Field(default_factory=list)
    created_at: datetime | None = None

    @field_validator("program", "budget_report", "budget_validation")
    @classmethod
    def normalize_routing_links(cls, value: Any) -> Any:
        """Remplace les anciennes URL API OSRM par des liens cartographiques."""
        return normalize_routing_urls(value)


class DashboardResponse(BaseModel):
    """Données complètes du tableau de bord."""

    user: UserResponse
    stats: DashboardStats
    recent_history: list[HistoryItemResponse] = Field(default_factory=list)
    recent_conversations: list[ConversationSummaryResponse] = Field(
        default_factory=list
    )
    latest_plan: LatestPlanSummary | None = None
