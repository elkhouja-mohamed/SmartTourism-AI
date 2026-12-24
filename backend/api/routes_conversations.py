"""Routes FastAPI des conversations personnelles avec l'agent IA."""

from fastapi import APIRouter, HTTPException, Response, status
from loguru import logger

from ai_agent.graph import run_agent
from ai_agent.memory import (
    conversation_thread_id,
    delete_conversation_checkpoints,
    get_checkpointer_for_bind,
)
from backend.api.agent_turn import execute_agent_turn
from backend.api.dependencies import CurrentUser, DbSession
from backend.core.errors import INTERNAL_ERROR_DETAIL
from backend.database.conversation_repository import (
    create_conversation,
    delete_conversation,
    get_conversation,
    list_conversations,
    list_messages,
)
from backend.database.models import ConversationRecord
from backend.schemas.conversation import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationMessageRequest,
    ConversationMessageResponse,
    ConversationReplyResponse,
    ConversationSummaryResponse,
)

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


def _conversation_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Conversation introuvable.",
    )


def _summary(conversation: ConversationRecord) -> ConversationSummaryResponse:
    return ConversationSummaryResponse.model_validate(conversation)


@router.post(
    "",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Créer une conversation",
)
def create_user_conversation(
    current_user: CurrentUser,
    db: DbSession,
    payload: ConversationCreateRequest | None = None,
) -> ConversationDetailResponse:
    """Crée une nouvelle conversation vide pour l'utilisateur connecté."""
    title = payload.title if payload is not None else None
    conversation = create_conversation(
        db,
        user_id=current_user.id,
        title=title,
    )
    db.commit()
    db.refresh(conversation)
    return ConversationDetailResponse(
        **_summary(conversation).model_dump(),
        messages=[],
    )


@router.get(
    "",
    response_model=list[ConversationSummaryResponse],
    summary="Lister ses conversations",
)
def read_conversations(
    current_user: CurrentUser,
    db: DbSession,
) -> list[ConversationSummaryResponse]:
    """Liste uniquement les conversations de l'utilisateur connecté."""
    conversations = list_conversations(db, user_id=current_user.id)
    return [_summary(conversation) for conversation in conversations]


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Consulter une conversation",
)
def read_conversation(
    conversation_id: int,
    current_user: CurrentUser,
    db: DbSession,
) -> ConversationDetailResponse:
    """Retourne une conversation avec ses messages si elle appartient à l'utilisateur."""
    conversation = get_conversation(
        db,
        user_id=current_user.id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise _conversation_not_found()

    messages = list_messages(db, conversation_id=conversation.id)
    return ConversationDetailResponse(
        **_summary(conversation).model_dump(),
        messages=[
            ConversationMessageResponse.model_validate(message)
            for message in messages
        ],
    )


@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer une conversation",
)
def remove_conversation(
    conversation_id: int,
    current_user: CurrentUser,
    db: DbSession,
) -> Response:
    """Supprime une conversation et tous ses messages (propriétaire uniquement)."""
    checkpointer = get_checkpointer_for_bind(db.get_bind())
    thread_id = conversation_thread_id(current_user.id, conversation_id)
    deleted = delete_conversation(
        db,
        user_id=current_user.id,
        conversation_id=conversation_id,
    )
    if not deleted:
        raise _conversation_not_found()
    db.commit()
    try:
        delete_conversation_checkpoints(
            checkpointer,
            user_id=current_user.id,
            conversation_id=conversation_id,
        )
    except Exception as exc:  # noqa: BLE001 - la conversation est déjà supprimée
        logger.warning(
            "Checkpoints non supprimés pour {}: {}", thread_id, exc
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{conversation_id}/messages",
    response_model=ConversationReplyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Envoyer un message à l'agent",
)
def send_conversation_message(
    conversation_id: int,
    payload: ConversationMessageRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> ConversationReplyResponse:
    """Envoie un message à l'agent en conservant le contexte de la conversation."""
    conversation = get_conversation(
        db,
        user_id=current_user.id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise _conversation_not_found()

    try:
        turn = execute_agent_turn(
            db,
            user=current_user,
            conversation=conversation,
            query=payload.content,
            runner=run_agent,
        )
    except Exception as exc:
        logger.exception("Erreur lors de l'exécution de l'agent conversationnel")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=INTERNAL_ERROR_DETAIL,
        ) from exc

    return ConversationReplyResponse(
        conversation=_summary(turn.conversation),
        user_message=ConversationMessageResponse.model_validate(
            turn.user_message
        ),
        assistant_message=ConversationMessageResponse.model_validate(
            turn.assistant_message
        ),
        agent=turn.agent,
    )
