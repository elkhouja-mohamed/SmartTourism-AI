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
- `tools/geocoding.py` : géocodage Nominatim et recherche POI bornée (repli)
- `tools/overpass.py` : recherche de lieux OpenStreetMap (Overpass API)
- `tools/tourism.py` : fonctions haut niveau de récupération des lieux
- `tools/models.py` : modèles communs `Place` et `GeoPoint`
- `tools/normalization.py` : nettoyage, validation et déduplication des lieux
- `tools/collector.py` : collecte des lieux d'une ville (Overpass + repli Nominatim)
- `tools/exporter.py` : export JSON dans `data/raw/` et `data/processed/`
- `tools/pipeline.py` : pipeline collecte → normalisation → export → base
- `tools/cli.py` : interface en ligne de commande de collecte et consultation
- `backend/database/session.py` : connexion PostgreSQL/SQLite et sessions
- `backend/database/models.py` : table SQLAlchemy `places`
- `backend/database/repository.py` : enregistrement (upsert) et lecture des lieux

## Collecte et préparation des données (Phase 2)

Le pipeline collecte des lieux touristiques depuis OpenStreetMap avec des
services gratuits et sans abonnement :

1. géocodage de la ville via Nominatim ;
2. interrogation d'Overpass API (`tourism`, `historic`, `leisure`) avec
   timeout, circuit breaker et repli sur les autres instances ;
3. en cas d'échec ou d'absence de résultat Overpass, repli automatique sur la
   recherche POI bornée Nominatim (catégories touristiques, hébergements exclus) ;
4. normalisation des champs (nettoyage des espaces, valeurs vides/génériques
   remplacées par `null`, coordonnées validées) ;
5. déduplication par identité OSM (`osm_type` + `osm_id`) ou par
   nom + ville + position proche, en fusionnant les informations manquantes ;
6. stockage en base locale PostgreSQL (table `places`, clé unique
   `dedupe_key`) : un lieu déjà présent est mis à jour sans jamais effacer une
   information existante ;
7. export JSON brut horodaté dans `data/raw/` et normalisé dans
   `data/processed/`.

Chaque lieu normalisé contient : `name`, `category`, `latitude`, `longitude`,
`city`, `address`, `description`, `opening_hours`, `website`, `cuisine`,
`source`, `osm_type` et `osm_id`. Les informations absentes restent `null` et
ne sont jamais inventées.

### Commandes

```bash
# Créer la table locale
python -m tools.cli init-db

# Collecter, normaliser, exporter et enregistrer les lieux d'une ville
python -m tools.cli collect --city Marrakech --limit 50

# Consulter les lieux enregistrés
python -m tools.cli list --city Marrakech --limit 20
```

La connexion PostgreSQL utilise `DATABASE_URL` si elle est valide, sinon elle
est reconstruite à partir de `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` et
`DB_PASSWORD` (utile si le mot de passe contient `@` ou `:`).

### Résilience Overpass

Les instances publiques Overpass peuvent être instables. Deux variables
permettent d'adapter le comportement :

```bash
# Timeout par instance en secondes (5 s par défaut)
OVERPASS_TIMEOUT_SECONDS=5

# Désactiver Overpass et utiliser directement le repli Nominatim
OVERPASS_ENABLED=false
```

Lorsqu'Overpass est désactivé ou indisponible, la collecte bascule
automatiquement sur la recherche POI Nominatim, sans bloquer l'API.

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
