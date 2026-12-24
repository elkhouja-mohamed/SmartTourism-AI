from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from loguru import logger
from sqlalchemy import text

from backend.api.dependencies import DbSession
from backend.api.routes_agent import router as agent_router
from backend.api.routes_auth import router as auth_router
from backend.api.routes_conversations import router as conversations_router
from backend.api.routes_dashboard import router as dashboard_router
from backend.api.routes_history import router as history_router
from backend.api.routes_planning import router as planning_router
from backend.core.errors import HEALTH_DATABASE_UNAVAILABLE, INTERNAL_ERROR_DETAIL
from backend.core.http_middleware import (
    REQUEST_ID_HEADER,
    get_request_id,
    request_context_middleware,
)
from backend.core.logging import configure_logging
from backend.database.session import init_db

configure_logging()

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

app.middleware("http")(request_context_middleware)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Masque les détails internes et renvoie un identifiant de corrélation."""
    request_id = get_request_id(request)
    logger.bind(request_id=request_id or "-").opt(exception=exc).error(
        "Exception non gérée: {} {}",
        request.method,
        request.url.path,
    )
    headers = {REQUEST_ID_HEADER: request_id} if request_id else None
    return JSONResponse(
        status_code=500,
        content={
            "detail": INTERNAL_ERROR_DETAIL,
            "request_id": request_id or None,
        },
        headers=headers,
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
        "health_db": "/health/db",
    }


@app.get("/health", tags=["system"])
def health():
    """Sonde de liveness : lenteur ou panne base non bloquante."""
    return {"status": "ok"}


@app.get("/health/db", tags=["system"])
def health_db(db: DbSession) -> JSONResponse:
    """Sonde de readiness : vérifie l'accès réel à la base de données."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - toute panne DB rend le service indisponible
        try:
            db.rollback()
        except Exception:  # noqa: BLE001 - nettoyage best effort
            pass
        logger.warning(
            "Healthcheck base de données en échec: {}",
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=503,
            content=HEALTH_DATABASE_UNAVAILABLE,
        )
    return JSONResponse(status_code=200, content={"status": "ok", "database": "ok"})
