"""Exécution d'un tour de conversation et construction de la réponse API.

Ce module centralise la logique commune aux routes de conversation et de
planification : appel de l'agent LangGraph avec le `thread_id` isolé par
utilisateur, persistance des messages, ajout à l'historique personnel et
construction d'une réponse structurée (programme, budget, lieux, étapes).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from ai_agent.graph import run_agent as default_run_agent
from ai_agent.memory import conversation_thread_id, get_checkpointer_for_bind
from ai_agent.state import Intent
from backend.database.auth_repository import add_history_entry
from backend.database.conversation_repository import (
    add_message,
    conversation_history,
)
from backend.database.models import (
    ConversationMessageRecord,
    ConversationRecord,
    UserRecord,
)
from backend.schemas.agent import AgentResponse

EMPTY_RESPONSE_FALLBACK = (
    "Je n'ai pas pu générer de réponse. Veuillez reformuler votre demande."
)

AgentRunner = Callable[..., dict[str, Any]]


def response_text(state: dict[str, Any]) -> str:
    """Retourne une réponse utilisateur non vide pour toutes les routes agent."""
    return str(state.get("response") or "").strip() or EMPTY_RESPONSE_FALLBACK


def intent_value(state: dict[str, Any]) -> str:
    """Retourne l'intention sous forme de chaîne sérialisable."""
    intent = state.get("intent", Intent.GENERAL)
    return intent.value if isinstance(intent, Intent) else str(intent)


def _structured(state: dict[str, Any], key: str) -> Any:
    value = state.get(key)
    return value if value is not None else None


def build_agent_response(
    state: dict[str, Any],
    *,
    query: str | None = None,
) -> AgentResponse:
    """Construit le schéma public `AgentResponse` à partir de l'état LangGraph."""
    entities = state.get("entities") or {}
    if not isinstance(entities, dict):
        entities = {}
    return AgentResponse(
        query=str(state.get("query") or query or ""),
        language=str(state.get("language") or "fr"),
        intent=intent_value(state),
        confidence=float(state.get("confidence", 0.0)),
        analysis_source=str(state.get("analysis_source", "rules")),
        entities=entities,
        places=state.get("places") or [],
        response=response_text(state),
        steps=state.get("steps") or [],
        program=_structured(state, "program"),
        budget_report=_structured(state, "budget_report"),
        budget_validation=_structured(state, "budget_validation"),
        budget_alternatives=_structured(state, "budget_alternatives"),
        modification=_structured(state, "modification"),
        modification_result=_structured(state, "modification_result"),
        tool_results=state.get("tool_results") or [],
    )


def build_message_details(
    state: dict[str, Any],
    *,
    thread_id: str | None = None,
) -> dict[str, Any]:
    """Métadonnées structurées conservées avec le message assistant."""
    entities = state.get("entities") or {}
    if not isinstance(entities, dict):
        entities = {}
    return {
        "intent": intent_value(state),
        "confidence": float(state.get("confidence", 0.0)),
        "analysis_source": str(state.get("analysis_source", "rules")),
        "entities": entities,
        "places": state.get("places") or [],
        "steps": state.get("steps") or [],
        "program": state.get("program"),
        "budget_report": state.get("budget_report"),
        "budget_validation": state.get("budget_validation"),
        "budget_alternatives": state.get("budget_alternatives"),
        "modification": state.get("modification"),
        "modification_result": state.get("modification_result"),
        "thread_id": thread_id,
    }


@dataclass
class AgentTurn:
    """Résultat complet d'un échange avec l'agent."""

    state: dict[str, Any]
    agent: AgentResponse
    conversation: ConversationRecord
    user_message: ConversationMessageRecord
    assistant_message: ConversationMessageRecord


def execute_agent_turn(
    db: Session,
    *,
    user: UserRecord,
    conversation: ConversationRecord,
    query: str,
    runner: AgentRunner | None = None,
) -> AgentTurn:
    """Exécute l'agent, persiste l'échange et retourne les objets rafraîchis.

    `runner` permet aux tests et aux routes d'injecter une implémentation
    spécifique (par exemple pour désactiver le LLM) sans dupliquer la logique
    de persistance.
    """
    run_agent = runner or default_run_agent
    history = conversation_history(
        db,
        conversation_id=conversation.id,
        limit=20,
    )
    checkpointer = get_checkpointer_for_bind(db.get_bind())
    thread_id = conversation_thread_id(user.id, conversation.id)

    state = run_agent(
        query,
        history=history,
        thread_id=thread_id,
        checkpointer=checkpointer,
        user_id=user.id,
        conversation_id=conversation.id,
    )

    answer = response_text(state)

    entities = state.get("entities") or {}
    if not isinstance(entities, dict):
        entities = {}
    destination = entities.get("destination")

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
        content=answer,
        details=build_message_details(state, thread_id=thread_id),
    )
    add_history_entry(
        db,
        user_id=user.id,
        activity_type=intent_value(state),
        request=query,
        response=answer,
        destination=destination if isinstance(destination, str) else None,
    )
    db.commit()

    for record in (conversation, user_message, assistant_message):
        db.refresh(record)

    return AgentTurn(
        state=state,
        agent=build_agent_response(state, query=query),
        conversation=conversation,
        user_message=user_message,
        assistant_message=assistant_message,
    )
