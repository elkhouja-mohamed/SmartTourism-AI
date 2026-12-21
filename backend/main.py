from contextlib import asynccontextmanager

from fastapi import FastAPI
from loguru import logger

from backend.api.routes_agent import router as agent_router
from backend.api.routes_auth import router as auth_router
from backend.api.routes_conversations import router as conversations_router
from backend.api.routes_history import router as history_router
from backend.database.session import init_db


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
    description="Agent intelligent de planification touristique",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(agent_router)
app.include_router(auth_router)
app.include_router(conversations_router)
app.include_router(history_router)


@app.get("/")
def home():
    return {"message": "Smart Tourism AI API is running"}


@app.get("/health")
def health():
    return {"status": "ok"}
