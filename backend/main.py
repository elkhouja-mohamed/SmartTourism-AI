from fastapi import FastAPI

from backend.api.routes_agent import router as agent_router

app = FastAPI(
    title="Smart Tourism AI",
    description="Agent intelligent de planification touristique",
    version="0.1.0",
)

app.include_router(agent_router)

@app.get("/")
def home():
    return {"message": "Smart Tourism AI API is running"}

@app.get("/health")
def health():
    return {"status": "ok"}
