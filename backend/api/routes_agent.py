"""Routes FastAPI exposant l'agent touristique intelligent."""

from fastapi import APIRouter, HTTPException
from loguru import logger

from ai_agent.graph import run_agent
from ai_agent.llm import test_llm_connection
from ai_agent.state import Intent
from backend.schemas.agent import AgentRequest, AgentResponse

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post("/ask", response_model=AgentResponse)
def ask_agent(payload: AgentRequest) -> AgentResponse:
    """Traite une demande utilisateur via le graphe LangGraph."""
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

    return AgentResponse(
        query=state.get("query", query),
        language=state.get("language", "fr"),
        intent=intent_value,
        confidence=float(state.get("confidence", 0.0)),
        analysis_source=state.get("analysis_source", "rules"),
        entities=state.get("entities", {}),
        places=state.get("places", []),
        response=state.get("response", ""),
        steps=state.get("steps", []),
    )


@router.get("/llm-check")
def llm_check() -> dict:
    """Vérifie la communication avec le modèle Gemini configuré."""
    return test_llm_connection()
