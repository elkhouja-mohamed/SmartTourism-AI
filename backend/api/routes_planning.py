"""Routes FastAPI de planification touristique et d'estimation budgétaire.

Ces routes réutilisent le graphe LangGraph et le moteur de planification déjà
présents : elles ne dupliquent ni la recherche d'outils ni le calcul du budget.
Elles exposent simplement un formulaire structuré au frontend Streamlit et
persistent chaque demande comme une conversation personnelle.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from loguru import logger

from ai_agent.graph import run_agent
from backend.api.agent_turn import execute_agent_turn
from backend.api.dependencies import CurrentUser, DbSession
from backend.core.errors import INTERNAL_ERROR_DETAIL
from backend.database.conversation_repository import (
    create_conversation,
    delete_conversation,
    get_conversation,
    latest_plan_message,
)
from backend.schemas.conversation import ConversationSummaryResponse
from backend.schemas.planning import (
    BudgetEstimateRequest,
    BudgetEstimateResponse,
    LatestPlanResponse,
    TripPlanRequest,
    TripPlanResponse,
)

router = APIRouter(prefix="/api/planning", tags=["planning"])


def _planning_query(payload: TripPlanRequest) -> str:
    """Traduit le formulaire structuré en demande compréhensible par l'agent."""
    adults_label = "adulte" if payload.adults == 1 else "adultes"
    parts = [
        f"Organise-moi un séjour de {payload.days} jour(s) à {payload.destination} "
        f"pour {payload.adults} {adults_label}"
    ]
    if payload.budget is not None:
        parts.append(
            f"avec un budget de {payload.budget:g} {payload.currency}"
        )
    if payload.check_in_date and payload.check_out_date:
        parts.append(
            f"Dates du séjour : {payload.check_in_date.isoformat()} "
            f"au {payload.check_out_date.isoformat()}"
        )
    if payload.interests:
        parts.append("Centres d'intérêt : " + ", ".join(payload.interests))
    if payload.constraints:
        parts.append("Contraintes : " + ", ".join(payload.constraints))
    return ". ".join(parts) + "."


def _budget_query(payload: BudgetEstimateRequest) -> str:
    """Construit une demande d'estimation budgétaire."""
    adults_label = "adulte" if payload.adults == 1 else "adultes"
    parts = [
        f"Combien coûte un séjour de {payload.days} jour(s) à {payload.destination} "
        f"pour {payload.adults} {adults_label}"
    ]
    if payload.budget is not None:
        parts.append(f"avec un budget de {payload.budget:g} {payload.currency}")
    if payload.check_in_date and payload.check_out_date:
        parts.append(
            f"Dates du séjour : {payload.check_in_date.isoformat()} "
            f"au {payload.check_out_date.isoformat()}"
        )
    return " ".join(parts) + " ?"


def _conversation_or_404(
    db: DbSession,
    *,
    user_id: int,
    conversation_id: int,
):
    conversation = get_conversation(
        db,
        user_id=user_id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation introuvable.",
        )
    return conversation


def _run_turn(
    db: DbSession,
    *,
    user,
    conversation,
    query: str,
    created: bool,
):
    """Exécute le tour et nettoie la conversation vide en cas d'échec."""
    try:
        return execute_agent_turn(
            db,
            user=user,
            conversation=conversation,
            query=query,
            runner=run_agent,
        )
    except Exception as exc:
        logger.exception("Erreur lors de la planification touristique")
        if created:
            try:
                delete_conversation(
                    db,
                    user_id=user.id,
                    conversation_id=conversation.id,
                )
                db.commit()
            except Exception:  # noqa: BLE001 - nettoyage best effort
                db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=INTERNAL_ERROR_DETAIL,
        ) from exc


@router.post(
    "/plan",
    response_model=TripPlanResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Planifier un séjour",
)
def plan_trip(
    payload: TripPlanRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> TripPlanResponse:
    """Génère un itinéraire complet (lieux, restaurants, hébergements, budget)."""
    created = False
    if payload.conversation_id is not None:
        conversation = _conversation_or_404(
            db,
            user_id=current_user.id,
            conversation_id=payload.conversation_id,
        )
    else:
        title = payload.title or (
            f"Séjour {payload.days} j à {payload.destination}"
        )
        conversation = create_conversation(
            db,
            user_id=current_user.id,
            title=title,
        )
        db.commit()
        db.refresh(conversation)
        created = True

    turn = _run_turn(
        db,
        user=current_user,
        conversation=conversation,
        query=_planning_query(payload),
        created=created,
    )
    return TripPlanResponse(
        conversation=ConversationSummaryResponse.model_validate(
            turn.conversation
        ),
        agent=turn.agent,
    )


@router.post(
    "/budget",
    response_model=BudgetEstimateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Estimer un budget de séjour",
)
def estimate_budget(
    payload: BudgetEstimateRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> BudgetEstimateResponse:
    """Estime le budget d'un séjour via l'agent et le moteur existant."""
    created = False
    if payload.conversation_id is not None:
        conversation = _conversation_or_404(
            db,
            user_id=current_user.id,
            conversation_id=payload.conversation_id,
        )
    else:
        conversation = create_conversation(
            db,
            user_id=current_user.id,
            title=f"Budget {payload.days} j à {payload.destination}",
        )
        db.commit()
        db.refresh(conversation)
        created = True

    turn = _run_turn(
        db,
        user=current_user,
        conversation=conversation,
        query=_budget_query(payload),
        created=created,
    )
    return BudgetEstimateResponse(
        conversation=ConversationSummaryResponse.model_validate(
            turn.conversation
        ),
        agent=turn.agent,
    )


def _latest_plan_from_details(
    message,
) -> LatestPlanResponse:
    details: dict[str, Any] = message.details if isinstance(message.details, dict) else {}
    return LatestPlanResponse(
        found=True,
        conversation_id=message.conversation_id,
        program=details.get("program"),
        budget_report=details.get("budget_report"),
        budget_validation=details.get("budget_validation"),
        budget_alternatives=details.get("budget_alternatives"),
        places=details.get("places") or [],
        entities=details.get("entities") or {},
        created_at=message.created_at,
    )


@router.get(
    "/latest",
    response_model=LatestPlanResponse,
    summary="Dernier itinéraire enregistré",
)
def latest_plan(
    current_user: CurrentUser,
    db: DbSession,
) -> LatestPlanResponse:
    """Retourne le dernier programme de l'utilisateur, toutes conversations confondues."""
    message = latest_plan_message(db, user_id=current_user.id)
    if message is None:
        return LatestPlanResponse(found=False)
    return _latest_plan_from_details(message)
