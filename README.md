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

## Tests

```bash
pytest
```
