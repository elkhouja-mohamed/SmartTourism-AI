"""Routes FastAPI du tableau de bord personnel."""

from fastapi import APIRouter

from backend.api.dependencies import CurrentUser, DbSession
from backend.database.auth_repository import (
    count_distinct_destinations,
    count_history_entries,
    list_history_entries,
)
from backend.database.conversation_repository import (
    count_conversations,
    count_messages,
    latest_plan_message,
    list_conversations,
)
from backend.schemas.auth import HistoryItemResponse, UserResponse
from backend.schemas.conversation import ConversationSummaryResponse
from backend.schemas.dashboard import (
    DashboardResponse,
    DashboardStats,
    LatestPlanSummary,
)

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get(
    "",
    response_model=DashboardResponse,
    summary="Tableau de bord de l'utilisateur",
)
def read_dashboard(
    current_user: CurrentUser,
    db: DbSession,
) -> DashboardResponse:
    """Agrège les statistiques, activités récentes et dernier itinéraire."""
    recent_history = list_history_entries(db, current_user.id, limit=8)
    recent_conversations = list_conversations(
        db,
        user_id=current_user.id,
        limit=6,
    )
    latest_message = latest_plan_message(db, user_id=current_user.id)

    latest_plan = None
    if latest_message is not None:
        details = (
            latest_message.details
            if isinstance(latest_message.details, dict)
            else {}
        )
        latest_plan = LatestPlanSummary(
            conversation_id=latest_message.conversation_id,
            program=details.get("program"),
            budget_report=details.get("budget_report"),
            budget_validation=details.get("budget_validation"),
            places=details.get("places") or [],
            created_at=latest_message.created_at,
        )

    stats = DashboardStats(
        conversations=count_conversations(db, user_id=current_user.id),
        messages=count_messages(db, user_id=current_user.id),
        history_entries=count_history_entries(db, current_user.id),
        trip_plans=count_history_entries(
            db,
            current_user.id,
            activity_type="trip_planning",
        ),
        destinations=count_distinct_destinations(db, current_user.id),
    )

    return DashboardResponse(
        user=UserResponse.model_validate(current_user),
        stats=stats,
        recent_history=[
            HistoryItemResponse.model_validate(entry)
            for entry in recent_history
        ],
        recent_conversations=[
            ConversationSummaryResponse.model_validate(conversation)
            for conversation in recent_conversations
        ],
        latest_plan=latest_plan,
    )
