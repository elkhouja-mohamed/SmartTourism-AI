# Smart Tourism AI

Agent intelligent de planification touristique.

## Technologies

- Python
- Google Gemini API
- LangGraph
- FastAPI
- PostgreSQL
- Streamlit
- OpenStreetMap
- Overpass API
- Nominatim

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Configurer GEMINI_API_KEY dans le fichier .env.

## Backend

```bash
uvicorn backend.main:app --reload
```

## Frontend

```bash
streamlit run frontend/app.py
```

## Architecture

- `backend/core/config.py` : configuration centralisée (`.env`, `pydantic-settings`)
- `backend/api/routes_agent.py` : routes FastAPI de l'agent
- `ai_agent/llm.py` : accès Gemini et test de connexion
- `ai_agent/state.py` : état partagé LangGraph et intentions
- `ai_agent/intent.py` : compréhension des demandes (règles + LLM structuré)
- `ai_agent/nodes/` : nœuds de l'agent (compréhension, recherche, itinéraire, restaurants, budget, général)
- `ai_agent/graph.py` : graphe LangGraph et routage conditionnel
- `tools/geocoding.py` : géocodage Nominatim
- `tools/overpass.py` : recherche de lieux OpenStreetMap (Overpass API)
- `tools/tourism.py` : fonctions haut niveau de récupération des lieux

## API

- `GET /health` : état de l'API
- `POST /api/agent/ask` : demande en langage naturel (`{"query": "..."}`)
- `GET /api/agent/llm-check` : diagnostic de connexion Gemini

## Tests

```bash
pytest
```

Test réel Gemini (optionnel) :

```bash
RUN_LIVE_TESTS=1 pytest tests/test_llm.py
```
