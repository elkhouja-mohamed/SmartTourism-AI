"""Routes FastAPI exposant l'agent touristique intelligent."""

from fastapi import APIRouter, HTTPException
from loguru import logger

from ai_agent.graph import run_agent
from ai_agent.llm import test_llm_connection
from ai_agent.state import Intent
from backend.api.dependencies import DbSession, OptionalCurrentUser
from backend.database.auth_repository import add_history_entry
from backend.schemas.agent import AgentRequest, AgentResponse

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post("/ask", response_model=AgentResponse)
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

    try:
        state = run_agent(query)
    except Exception as exc:
        logger.exception("Erreur lors de l'exécution de l'agent")
        raise HTTPException(
            status_code=500,
            detail=f"Erreur interne de l'agent: {exc}",
        ) from exc

    intent = state.get("intent", Intent.GENERAL)
    if isinstance(intent, Intent):
        intent_value = intent.value
    else:
        intent_value = str(intent)

    response_text = state.get("response", "")
    entities = state.get("entities", {})
    destination = (
        entities.get("destination") if isinstance(entities, dict) else None
    )

    if current_user is not None:
        try:
            add_history_entry(
                db,
                user_id=current_user.id,
                activity_type=intent_value,
                request=query,
                response=response_text,
                destination=destination,
            )
            db.commit()
        except Exception as exc:  # noqa: BLE001 - ne pas casser la réponse agent
            db.rollback()
            logger.warning("Historique non enregistré: {}", exc)

    return AgentResponse(
        query=state.get("query", query),
        language=state.get("language", "fr"),
        intent=intent_value,
        confidence=float(state.get("confidence", 0.0)),
        analysis_source=state.get("analysis_source", "rules"),
        entities=entities,
        places=state.get("places", []),
        response=response_text,
        steps=state.get("steps", []),
    )


@router.get("/llm-check")
def llm_check() -> dict:
    """Vérifie la communication avec le modèle Gemini configuré."""
    return test_llm_connection()
