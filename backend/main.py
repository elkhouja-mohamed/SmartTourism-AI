from fastapi import FastAPI

app = FastAPI(
    title="Smart Tourism AI",
    description="Agent intelligent de planification touristique",
    version="0.1.0",
)

@app.get("/")
def home():
    return {"message": "Smart Tourism AI API is running"}

@app.get("/health")
def health():
    return {"status": "ok"}
