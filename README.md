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

## Authentification et espace utilisateur

- Inscription (`/api/auth/signup`) : validation des champs, e-mail unique (insensible à la casse), mot de passe haché avec Argon2id.
- Connexion (`/api/auth/login`) : jeton de session opaque stocké haché en base, cookie `HttpOnly` (`smart_tourism_session`) et en-tête `Authorization: Bearer`.
- Routes protégées : `/api/auth/me`, `/api/history`, `/api/history/{entry_id}`. L'utilisateur est toujours déduit du jeton de session, jamais d'un `user_id` envoyé par le client.
- Déconnexion (`/api/auth/logout`) : révocation de la session côté serveur et suppression du cookie.
- Historique personnel : chaque appel authentifié à `/api/agent/ask` ou via une conversation enregistre automatiquement l'interaction (type d'activité, destination, demande, réponse) pour l'utilisateur connecté.
- Tables : `users`, `user_sessions`, `user_history` (relation One-to-Many `users` → `user_history`).

Variables optionnelles dans `.env` : `AUTH_SESSION_DURATION_HOURS` (24 par défaut), `AUTH_COOKIE_NAME`, `AUTH_COOKIE_SECURE=true` en production HTTPS.

## Conversations avec l'agent IA

L'onglet **Assistant** propose une interface de discussion complète :

- liste des conversations personnelles dans la barre latérale (création, reprise, suppression) ;
- sauvegarde automatique des messages utilisateur et des réponses de l'agent dans les tables `conversations` et `conversation_messages` ;
- contexte conversationnel transmis à LangGraph/Gemini pour comprendre les questions de suivi (« Où manger ? », « Et pour 2 jours ? ») ;
- mémoire persistante par `thread_id` LangGraph : le programme touristique et les préférences sont conservés dans les tables de checkpoints SQL (`agent_checkpoints`, `agent_checkpoint_blobs`, `agent_checkpoint_writes`), ce qui permet de retrouver le contexte après reconnexion ou redémarrage ;
- modification ciblée du programme (« Remplace le restaurant du deuxième jour », « Supprime l'activité du jour 3 ») sans recommencer toute la planification ;
- réponses structurées avec lieux trouvés, étapes de l'agent, bouton de copie et indicateur de réflexion ;
- message d'accueil et suggestions de questions pour une nouvelle conversation ;
- isolation stricte : chaque requête filtre les conversations et messages par l'utilisateur authentifié, et chaque `thread_id` inclut l'identifiant utilisateur (`user:{user_id}:conversation:{conversation_id}`).

Routes protégées :

- `POST /api/conversations` : créer une conversation ;
- `GET /api/conversations` : lister ses conversations ;
- `GET /api/conversations/{id}` : consulter une conversation et ses messages ;
- `DELETE /api/conversations/{id}` : supprimer une conversation ;
- `POST /api/conversations/{id}/messages` : envoyer un message à l'agent et sauvegarder l'échange.

## Planification, budget et cartes interactives

Le frontend propose quatre espaces complémentaires dans la barre latérale :

- **Tableau de bord** : statistiques personnelles (conversations, messages, itinéraires, destinations), activités récentes, conversations récentes et aperçu du dernier itinéraire avec carte et budget ;
- **Assistant** : conversation libre avec l'agent, enrichie d'une carte interactive, de l'itinéraire jour par jour et du rapport budgétaire lorsqu'ils sont disponibles ;
- **Planification** : formulaire structuré (destination, durée, budget, devise, préférences, contraintes) qui génère un itinéraire complet, sa carte Folium/OpenStreetMap, son budget et des alternatives en cas de dépassement ;
- **Budget** : rapport du dernier séjour (coût des prix explicites, estimation indicative, budget défini, budget restant, ventilation par catégorie, éléments sans prix) et formulaire d'estimation rapide.

Les cartes sont construites avec **Folium** sur des tuiles **OpenStreetMap** : marqueurs colorés par catégorie (culture, nature, restaurants, hébergements, activités, shopping), légende, popups détaillés avec adresse/horaires/prix/source, contrôle des calques et tracés des déplacements de chaque journée lorsqu'un programme est disponible.

Routes protégées ajoutées :

- `POST /api/planning/plan` : générer un itinéraire complet et le persister dans une conversation ;
- `POST /api/planning/budget` : estimer le budget d'un séjour ;
- `GET /api/planning/latest` : récupérer le dernier itinéraire de l'utilisateur ;
- `GET /api/dashboard` : statistiques, activités récentes et dernier itinéraire ;
- `PATCH /api/auth/me` : mettre à jour prénom, nom et adresse e-mail ;
- `POST /api/auth/change-password` : changer le mot de passe après vérification de l'ancien.

Les routes de planification réutilisent le graphe LangGraph et les outils existants ; elles ne dupliquent ni la recherche de lieux ni le calcul du budget. Chaque tour d'agent est centralisé dans `backend/api/agent_turn.py` et les messages assistant conservent les détails structurés (`program`, `budget_report`, `budget_validation`, `places`, `steps`, `entities`, `thread_id`) pour être restitués à la reconnexion.

## Agent autonome LangGraph et mémoire

Le graphe compilé (`ai_agent/graph.py`) orchestre un véritable agent, et non un
simple chatbot :

```text
understand_request -> detect_intent
    ├─ clarification (information indispensable manquante) -> END
    ├─ general (hors périmètre)                            -> END
    └─ plan_tools -> execute_tool (boucle sur les outils)
                  -> organize_results -> respond -> END
```

- `detect_intent` analyse la demande (règles + Gemini structuré), extrait les
  entités (destination, durée, budget, devise, intérêts, contraintes), fusionne
  avec la mémoire du thread et détecte les demandes de modification ciblée.
- `plan_tools` sélectionne de façon déterministe et explicable les outils utiles
  (un ou plusieurs à la fois) : `search_tourist_places`, `search_restaurants`,
  `search_accommodations`, `search_activities`, `calculate_trip_budget`.
- `execute_tool` exécute les outils un par un, gère les erreurs et accumule les
  résultats/sources sans jamais inventer de prix, horaire ou disponibilité.
- `organize_results` construit ou met à jour le programme jour par jour, applique
  les modifications (remplacement, ajout, suppression) et recalcule/valide le
  budget à partir des prix explicites (avec estimation indicative séparée).
- `respond_node` rédige la réponse finale avec les sources, ou bascule sur une
  réponse déterministe si le LLM est indisponible. Les appels LLM inutiles sont
  évités (recherche par outils = pas d'appel LLM obligatoire).
- `clarification` pose une question précise sans lancer d'outil lorsque la
  destination, le programme, le jour ou l'élément à modifier manque.

### Mémoire et isolation

```python
from ai_agent.graph import run_agent
from ai_agent.memory import SQLAlchemyCheckpointSaver, conversation_thread_id

saver = SQLAlchemyCheckpointSaver()
config = {
    "thread_id": conversation_thread_id(user_id=1, conversation_id=10),
    "checkpointer": saver,
    "user_id": 1,
    "conversation_id": 10,
}
run_agent(
    "Organise-moi un séjour de 3 jours à Marrakech avec un budget de 2 000 DH.",
    **config,
)
# Tour suivant : le programme est restauré depuis le checkpoint.
run_agent("Remplace le restaurant du deuxième jour", **config)
```

La route `POST /api/conversations/{id}/messages` passe automatiquement le
`thread_id` isolé par utilisateur et le checkpointer SQLAlchemy. La suppression
d'une conversation efface aussi ses checkpoints.

## Outils de recherche touristique

Quatre outils indépendants sont exposés à l'agent et exploitent en priorité
OpenStreetMap via Overpass API, avec repli automatique sur Nominatim :

| Outil | Usage | Paramètres principaux |
| --- | --- | --- |
| `search_tourist_places` | monuments, musées, sites historiques, attractions | `destination`, `limit`, `radius_meters` |
| `search_restaurants` | restaurants, cafés et lieux de restauration | `destination`, `cuisine`, `limit`, `radius_meters` |
| `search_accommodations` | hôtels, auberges, campings, hébergements | `destination`, `limit`, `radius_meters` |
| `search_activities` | activités culturelles, sportives et de loisirs | `destination`, `interests`, `limit`, `radius_meters` |

Chaque fonction retourne un `ToolResult` au format JSON commun :

```json
{
  "tool": "search_accommodations",
  "destination": "Marrakech",
  "retrieved_at": "2026-12-21T10:00:00Z",
  "status": "ok",
  "count": 1,
  "results": [
    {
      "name": "Riad Yasmine",
      "category": "hotel",
      "latitude": 31.63,
      "longitude": -7.99,
      "city": "Marrakech",
      "address": "Marrakech, Maroc",
      "description": null,
      "opening_hours": null,
      "website": null,
      "cuisine": null,
      "price": null,
      "price_currency": null,
      "availability": null,
      "source": "openstreetmap",
      "source_name": "OpenStreetMap (Overpass)",
      "source_url": "https://www.openstreetmap.org/node/123",
      "retrieved_at": "2026-12-21T10:00:00Z",
      "osm_type": "node",
      "osm_id": 123
    }
  ],
  "sources": [
    {
      "name": "OpenStreetMap (Overpass)",
      "url": "https://www.openstreetmap.org/node/123"
    }
  ],
  "errors": []
}
```

Les champs absents restent `null` : aucun prix, horaire ou disponibilité n'est
inventé. `status` vaut `ok`, `empty` (aucun résultat) ou `error` (destination
invalide, rayon hors limites, géocodage ou source indisponible). Les réponses de
l'agent comparent les options et ajoutent les liens de source consultables.

### Utilisation avec LangGraph et Gemini

```python
from tools.langchain_tools import TOURISM_TOOLS, bind_tools, build_tool_node
from tools.search_tools import search_accommodations

# Appel direct (retourne un ToolResult Pydantic)
result = search_accommodations("Marrakech", limit=5)
print(result.as_dict())

# Liaison des quatre outils à Gemini (choix automatique par le LLM)
llm_with_tools = bind_tools(llm)

# Nœud d'outils LangGraph prêt à l'emploi
tool_node = build_tool_node()
```

Le graphe LangGraph sélectionne automatiquement l'outil selon l'intention
détectée (`tourism_search`, `restaurants`, `accommodations`, `activities`) et
utilise le même format de données normalisé.

### Exemples de demandes

- « Que visiter à Marrakech ? » → `search_tourist_places`
- « Où manger marocain à Lyon ? » → `search_restaurants`
- « Hôtels à Marrakech » → `search_accommodations`
- « Activités culturelles à Marrakech » → `search_activities`

## Tests

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check . --exclude .venv
```

Tests dédiés au workflow et à la mémoire :

```bash
.venv/bin/python -m pytest tests/test_graph.py tests/test_memory.py tests/test_conversations.py -q
```

Tests des nouvelles fonctionnalités (planification, tableau de bord, profil, cartes et frontend) :

```bash
.venv/bin/python -m pytest tests/test_planning.py tests/test_dashboard.py tests/test_profile.py tests/test_map_view.py tests/test_frontend_app.py -q
```

## Architecture

- `backend/core/config.py` : configuration centralisée (`.env`, `pydantic-settings`)
- `backend/api/routes_agent.py` : routes FastAPI de l'agent
- `ai_agent/llm.py` : accès Gemini et test de connexion
- `ai_agent/state.py` : état partagé LangGraph, intentions et marqueur de remise à zéro des étapes
- `ai_agent/intent.py` : compréhension des demandes (règles + LLM structuré), entités et détection des modifications
- `ai_agent/memory.py` : checkpointer SQLAlchemy persistant, `thread_id` isolé par utilisateur, suppression des threads
- `ai_agent/nodes/understanding.py` : normalisation, détection d'intention, fusion du contexte et clarification
- `ai_agent/nodes/planner.py` : sélection autonome des outils (multi-outils, modification ciblée)
- `ai_agent/nodes/tool_executor.py` : exécution bouclée des outils, gestion d'erreurs et résultats normalisés
- `ai_agent/nodes/organizer.py` : construction/modification du programme et validation du budget
- `ai_agent/nodes/responder.py` : réponse finale, sources et mémorisation de l'échange
- `ai_agent/nodes/clarification.py` : questions ciblées lorsque des informations manquent
- `ai_agent/nodes/` : nœuds de l'agent (compréhension, recherche touristique, itinéraire, restaurants, hébergements, activités, budget, général)
- `ai_agent/graph.py` : graphe LangGraph, routages conditionnels, cache par checkpointer et exécution `run_agent`
- `ai_agent/context.py` : nettoyage et mise en forme de l'historique des échanges
- `tools/budget.py` : calcul et validation du budget touristique (prix explicites / estimation indicative)
- `tools/search_tools.py` : quatre outils de recherche au format JSON commun (`ToolResult`)
- `tools/langchain_tools.py` : déclarations `@tool`, `ToolNode` et liaison Gemini
- `tools/geocoding.py` : géocodage Nominatim et recherche POI bornée (repli)
- `tools/overpass.py` : recherche de lieux OpenStreetMap (Overpass API)
- `tools/tourism.py` : fonctions haut niveau de récupération des lieux (tourisme, restaurants, hébergements, activités)
- `tools/search_tools.py` : quatre outils publics au format JSON commun (`ToolResult`)
- `tools/langchain_tools.py` : déclarations `@tool`, `ToolNode` et liaison Gemini
- `tools/models.py` : modèles communs `Place`, `GeoPoint`, `ToolSource`, `ToolResult`
- `tools/normalization.py` : nettoyage, validation et déduplication des lieux
- `tools/collector.py` : collecte des lieux d'une ville (Overpass + repli Nominatim)
- `tools/exporter.py` : export JSON dans `data/raw/` et `data/processed/`
- `tools/pipeline.py` : pipeline collecte → normalisation → export → base
- `tools/cli.py` : interface en ligne de commande de collecte et consultation
- `backend/database/session.py` : connexion PostgreSQL/SQLite et sessions
- `backend/database/models.py` : tables SQLAlchemy `places`, `users`, `user_sessions`, `user_history`, `conversations`, `conversation_messages`
- `backend/database/repository.py` : enregistrement (upsert) et lecture des lieux
- `backend/database/auth_repository.py` : utilisateurs, sessions et historique personnel
- `backend/database/conversation_repository.py` : conversations, messages et isolation par utilisateur
- `backend/core/security.py` : hachage Argon2id et jetons de session
- `backend/api/routes_auth.py` : inscription, connexion, déconnexion, profil et mot de passe
- `backend/api/routes_planning.py` : planification de séjour et estimation budgétaire
- `backend/api/routes_dashboard.py` : tableau de bord personnel
- `backend/api/agent_turn.py` : exécution et persistance centralisées d'un tour d'agent
- `backend/api/routes_conversations.py` : conversation, messages et appel contextualisé à l'agent
- `backend/api/routes_history.py` : consultation et suppression de l'historique personnel
- `backend/api/dependencies.py` : résolution de l'utilisateur authentifié
- `backend/schemas/agent.py` : réponse structurée de l'agent (programme, budget, outils)
- `backend/schemas/planning.py` : schémas de planification et de budget
- `backend/schemas/dashboard.py` : schémas du tableau de bord
- `backend/schemas/auth.py` : schémas Pydantic d'authentification, de profil et d'historique
- `backend/schemas/conversation.py` : schémas Pydantic des conversations et messages
- `frontend/app.py` : application Streamlit (Login, Sign Up, Tableau de bord, Assistant, Planification, Budget, Mon espace)
- `frontend/api_client.py` : client HTTP du frontend vers l'API
- `frontend/views/` : pages Login, Sign Up, Tableau de bord, Assistant conversationnel, Planification, Budget, barre latérale des conversations et espace personnel
- `frontend/components/map_view.py` : cartes Folium/OpenStreetMap réutilisables (marqueurs, légende, popups, tracés)
- `frontend/components/itinerary.py` : affichage jour par jour d'un programme et de ses sources
- `frontend/components/budget_view.py` : synthèse budgétaire, budget restant et ventilation par catégorie
- `frontend/components/copy_button.py` : bouton de copie des réponses de l'agent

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
`price`, `price_currency`, `availability`, `source`, `source_name`,
`source_url`, `retrieved_at`, `osm_type` et `osm_id`. Les informations absentes
restent `null` et ne sont jamais inventées.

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
- `POST /api/auth/signup` / `POST /api/auth/login` / `POST /api/auth/logout` : authentification
- `GET /api/auth/me` / `PATCH /api/auth/me` / `POST /api/auth/change-password` : profil et sécurité
- `POST /api/agent/ask` : demande en langage naturel (`{"query": "..."}`)
- `GET /api/agent/llm-check` : diagnostic de connexion Gemini
- `POST /api/planning/plan` / `POST /api/planning/budget` / `GET /api/planning/latest` : planification et budget
- `GET /api/dashboard` : tableau de bord personnel
- `GET /api/conversations` / `POST /api/conversations` / `GET /api/conversations/{id}` / `DELETE /api/conversations/{id}` / `POST /api/conversations/{id}/messages` : conversations
- `GET /api/history` / `DELETE /api/history/{id}` : historique personnel
- Documentation interactive Swagger : `http://localhost:8000/docs`

## Tests

```bash
pytest
```

Test réel Gemini (optionnel) :

```bash
RUN_LIVE_TESTS=1 pytest tests/test_llm.py
```
