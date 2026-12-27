"""Routes FastAPI exposant l'agent touristique intelligent."""

from fastapi import APIRouter, HTTPException
from loguru import logger

from ai_agent.graph import run_agent
from ai_agent.llm import test_llm_connection
from ai_agent.memory import conversation_thread_id, get_checkpointer_for_bind
from backend.api.agent_turn import (
    build_agent_response,
    build_message_details,
    intent_value,
    response_text,
)
from backend.api.dependencies import DbSession, OptionalCurrentUser
from backend.core.errors import INTERNAL_ERROR_DETAIL
from backend.database.auth_repository import add_history_entry
from backend.database.conversation_repository import (
    add_message,
    conversation_history,
    get_conversation,
)
from backend.schemas.agent import AgentRequest, AgentResponse

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post(
    "/ask",
    response_model=AgentResponse,
    summary="Interroger l'agent touristique",
    description=(
        "Traite une demande en langage naturel via le graphe LangGraph. "
        "Les utilisateurs authentifiés peuvent fournir `conversation_id` pour "
        "conserver le contexte et enregistrer l'échange."
    ),
)
def ask_agent(
    payload: AgentRequest,
    db: DbSession,
    current_user: OptionalCurrentUser,
) -> AgentResponse:
    """Traite une demande utilisateur via le graphe LangGraph.

    Si l'utilisateur est authentifié, l'interaction est enregistrée dans son
    historique personnel. Les appels anonymes restent autorisés mais ne sont
    pas persistés.
    """
    query = payload.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="La demande ne peut pas être vide.")

    run_kwargs: dict = {}
    conversation = None
    thread_id = None
    if current_user is not None and payload.conversation_id is not None:
        conversation = get_conversation(
            db,
            user_id=current_user.id,
            conversation_id=payload.conversation_id,
        )
        if conversation is None:
            raise HTTPException(
                status_code=404,
                detail="Conversation introuvable.",
            )
        thread_id = conversation_thread_id(current_user.id, conversation.id)
        run_kwargs = {
            "history": conversation_history(
                db,
                conversation_id=conversation.id,
                limit=20,
            ),
            "thread_id": thread_id,
            "checkpointer": get_checkpointer_for_bind(db.get_bind()),
            "user_id": current_user.id,
            "conversation_id": conversation.id,
        }

    try:
        state = run_agent(query, **run_kwargs)
    except Exception as exc:
        logger.exception("Erreur lors de l'exécution de l'agent")
        raise HTTPException(
            status_code=500,
            detail=INTERNAL_ERROR_DETAIL,
        ) from exc

    intent = intent_value(state)
    agent_response = build_agent_response(state, query=query)
    entities = state.get("entities") or {}
    if not isinstance(entities, dict):
        entities = {}
    answer = response_text(state)
    destination = entities.get("destination")

    if current_user is not None:
        try:
            if conversation is not None:
                add_message(db, conversation, role="user", content=query)
                add_message(
                    db,
                    conversation,
                    role="assistant",
                    content=answer,
                    details=build_message_details(state, thread_id=thread_id),
                )
            add_history_entry(
                db,
                user_id=current_user.id,
                activity_type=intent,
                request=query,
                response=answer,
                destination=destination if isinstance(destination, str) else None,
            )
            db.commit()
        except Exception as exc:  # noqa: BLE001 - ne pas casser la réponse agent
            db.rollback()
            logger.warning("Historique non enregistré: {}", exc)

    return agent_response


@router.get(
    "/llm-check",
    summary="Diagnostic de connexion Gemini",
    description="Vérifie la configuration et la communication avec Google Gemini.",
)
def llm_check() -> dict:
    """Vérifie la communication avec le modèle Gemini configuré."""
    return test_llm_connection()
