"""Routes FastAPI des conversations personnelles avec l'agent IA."""

from fastapi import APIRouter, HTTPException, Response, status
from loguru import logger

from ai_agent.graph import run_agent
from ai_agent.memory import (
    conversation_thread_id,
    delete_conversation_checkpoints,
    get_checkpointer_for_bind,
)
from ai_agent.state import Intent
from backend.api.dependencies import CurrentUser, DbSession
from backend.database.auth_repository import add_history_entry
from backend.database.conversation_repository import (
    add_message,
    conversation_history,
    create_conversation,
    delete_conversation,
    get_conversation,
    list_conversations,
    list_messages,
)
from backend.database.models import ConversationRecord
from backend.schemas.agent import AgentResponse
from backend.schemas.conversation import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationMessageRequest,
    ConversationMessageResponse,
    ConversationReplyResponse,
    ConversationSummaryResponse,
)

router = APIRouter(prefix="/api/conversations", tags=["conversations"])

_EMPTY_RESPONSE_FALLBACK = (
    "Je n'ai pas pu générer de réponse. Veuillez reformuler votre demande."
)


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


@router.get("", response_model=list[ConversationSummaryResponse])
def read_conversations(
    current_user: CurrentUser,
    db: DbSession,
) -> list[ConversationSummaryResponse]:
    """Liste uniquement les conversations de l'utilisateur connecté."""
    conversations = list_conversations(db, user_id=current_user.id)
    return [_summary(conversation) for conversation in conversations]


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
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


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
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

    query = payload.content
    history = conversation_history(
        db,
        conversation_id=conversation.id,
        limit=20,
    )
    checkpointer = get_checkpointer_for_bind(db.get_bind())
    thread_id = conversation_thread_id(current_user.id, conversation.id)

    try:
        state = run_agent(
            query,
            history=history,
            thread_id=thread_id,
            checkpointer=checkpointer,
            user_id=current_user.id,
            conversation_id=conversation.id,
        )
    except Exception as exc:
        logger.exception("Erreur lors de l'exécution de l'agent conversationnel")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erreur interne de l'agent: {exc}",
        ) from exc

    intent = state.get("intent", Intent.GENERAL)
    intent_value = intent.value if isinstance(intent, Intent) else str(intent)
    response_text = str(state.get("response") or "").strip()
    if not response_text:
        response_text = _EMPTY_RESPONSE_FALLBACK

    entities = state.get("entities") or {}
    if not isinstance(entities, dict):
        entities = {}
    places = state.get("places") or []
    steps = state.get("steps") or []
    confidence = float(state.get("confidence", 0.0))
    analysis_source = str(state.get("analysis_source", "rules"))

    details = {
        "intent": intent_value,
        "confidence": confidence,
        "analysis_source": analysis_source,
        "entities": entities,
        "places": places,
        "steps": steps,
        "thread_id": thread_id,
    }

    user_message = add_message(
        db,
        conversation,
        role="user",
        content=query,
    )
    assistant_message = add_message(
        db,
        conversation,
        role="assistant",
        content=response_text,
        details=details,
    )
    destination = entities.get("destination")
    add_history_entry(
        db,
        user_id=current_user.id,
        activity_type=intent_value,
        request=query,
        response=response_text,
        destination=destination if isinstance(destination, str) else None,
    )
    db.commit()

    for record in (conversation, user_message, assistant_message):
        db.refresh(record)

    agent_response = AgentResponse(
        query=str(state.get("query") or query),
        language=str(state.get("language") or "fr"),
        intent=intent_value,
        confidence=confidence,
        analysis_source=analysis_source,
        entities=entities,
        places=places,
        response=response_text,
        steps=steps,
    )

    return ConversationReplyResponse(
        conversation=_summary(conversation),
        user_message=ConversationMessageResponse.model_validate(user_message),
        assistant_message=ConversationMessageResponse.model_validate(
            assistant_message
        ),
        agent=agent_response,
    )
