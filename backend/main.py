from contextlib import asynccontextmanager

from fastapi import FastAPI
from loguru import logger

from backend.api.routes_agent import router as agent_router
from backend.api.routes_auth import router as auth_router
from backend.api.routes_conversations import router as conversations_router
from backend.api.routes_dashboard import router as dashboard_router
from backend.api.routes_history import router as history_router
from backend.api.routes_planning import router as planning_router
from backend.database.session import init_db

OPENAPI_TAGS = [
    {
        "name": "agent",
        "description": "Agent touristique autonome (LangGraph + Gemini).",
    },
    {
        "name": "planning",
        "description": "Planification de séjours et estimation budgétaire.",
    },
    {
        "name": "dashboard",
        "description": "Indicateurs et activités récentes de l'utilisateur.",
    },
    {
        "name": "conversations",
        "description": "Conversations personnelles et mémoire persistante.",
    },
    {
        "name": "history",
        "description": "Historique personnel des interactions.",
    },
    {
        "name": "auth",
        "description": "Inscription, connexion, profil et sécurité du compte.",
    },
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Prépare la base locale sans empêcher le démarrage en cas d'échec."""
    try:
        init_db()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Initialisation de la base de données impossible: {}", exc)
    yield


app = FastAPI(
    title="Smart Tourism AI",
    description=(
        "API REST de l'agent intelligent de planification touristique : "
        "recherche de lieux, itinéraires, budget, conversations et mémoire "
        "persistante par utilisateur."
    ),
    version="0.2.0",
    openapi_tags=OPENAPI_TAGS,
    lifespan=lifespan,
)

app.include_router(agent_router)
app.include_router(auth_router)
app.include_router(conversations_router)
app.include_router(dashboard_router)
app.include_router(history_router)
app.include_router(planning_router)


@app.get("/", tags=["system"])
def home():
    return {
        "message": "Smart Tourism AI API is running",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok"}
