# Smart Tourism AI

Agent intelligent de planification touristique : recherche de lieux via OpenStreetMap,
construction d'itinéraires jour par jour, estimation budgétaire traçable, routage réel
OSRM, connecteurs tarifaires officiels et interface Streamlit.

## Fonctionnalités clés

- **Agent autonome LangGraph** : compréhension de la demande, sélection déterministe des
  outils, exécution, organisation du programme et réponse sourcée, avec mémoire persistante
  par conversation (`thread_id` isolé par utilisateur).
- **Recherche touristique** : lieux, restaurants, hébergements et activités via Overpass API,
  avec repli Nominatim en cas d'indisponibilité.
- **Planification complète** : itinéraire multi-jours sans répétition cyclique de lieux, de
  restaurants, d'hébergements ou d'activités ; trajets et coûts de transport par journée.
- **Budget maîtrisé** : prix confirmés, estimations sourcées et prix indisponibles sont
  distincts ; les prix sans devise ne sont pas calculés et les tarifs manquants ne valent
  jamais zéro. Le solde et la moyenne journalière ne sont affichés que si calculables.
- **Routage OSRM** : distances et durées réelles par mode (`foot`, `bike`, `car`) avec cache,
  disjoncteur et repli haversine explicitement marqué comme estimation.
- **Tarifs officiels** : flux JSON/CSV configurés et lecture des sites officiels (JSON-LD
  `Offer`, balises meta), avec provenance et fiabilité du prix.
- **Sécurité et exploitation** : authentification Argon2id + sessions opaques, cookie
  `Secure` forcé en production, limitation de débit, `X-Request-ID`, logs structurés,
  erreurs 500 génériques, protection SSRF des connecteurs HTTP, sondes `/health` et
  `/health/db`, migrations Alembic.

## Technologies

- Python 3.11+ (CI : Python 3.12)
- Google Gemini API (LangChain)
- LangGraph
- FastAPI
- SQLAlchemy, PostgreSQL (SQLite possible en développement/tests) et Alembic
- Streamlit, Folium / streamlit-folium
- OpenStreetMap : Overpass API, Nominatim, OSRM

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Renseigner GEMINI_API_KEY et la connexion base de données dans .env
```

Toutes les variables reconnues sont listées dans `.env.example` et détaillées dans la
section [Variables d'environnement](#variables-denvironnement). Le fichier `.env` n'est
jamais versionné.

## Démarrage

### Backend FastAPI

```bash
.venv/bin/uvicorn backend.main:app --reload
```

- Documentation interactive : <http://localhost:8000/docs>
- Liveness : `GET /health` → `{"status": "ok"}`
- Readiness (base de données) : `GET /health/db` → `{"status": "ok", "database": "ok"}` ou
  HTTP 503 `{"status": "error", "database": "unavailable"}`

En production, exécuter les migrations avant de démarrer (voir
[Migrations Alembic](#migrations-alembic)) et configurer `APP_ENV=production` pour forcer le
cookie de session `Secure` (HTTPS requis).

### Frontend Streamlit

```bash
.venv/bin/streamlit run frontend/app.py
```

Le client HTTP du frontend utilise `API_URL` (par défaut `http://localhost:8000`).

## Authentification, sécurité et exploitation

### Authentification et isolation

- Inscription (`POST /api/auth/signup`) : validation des champs, e-mail unique insensible à
  la casse, mot de passe haché avec Argon2id.
- Connexion (`POST /api/auth/login`) : jeton de session opaque stocké haché en base, cookie
  `HttpOnly` (`smart_tourism_session`) et en-tête `Authorization: Bearer`.
- Routes protégées : l'utilisateur est toujours déduit du jeton de session, jamais d'un
  `user_id` envoyé par le client.
- Déconnexion (`POST /api/auth/logout`) : révocation de la session côté serveur et suppression
  du cookie avec les mêmes attributs de sécurité.
- Profil : `GET/PATCH /api/auth/me`, changement de mot de passe via
  `POST /api/auth/change-password` (vérification de l'ancien mot de passe).
- Isolation stricte des conversations, messages, historiques et checkpoints par utilisateur ;
  un accès à une ressource d'un autre utilisateur renvoie 404.
- Cookie de session : `HttpOnly`, `SameSite=lax`, `Secure` si `AUTH_COOKIE_SECURE=true` **ou**
  si `APP_ENV=production` (valeur forcée même si la variable est à `false`).
- Tables : `users`, `user_sessions`, `user_history`, `conversations`,
  `conversation_messages`, `places` et tables de checkpoints LangGraph.

### Durcissement API

- **Erreurs 500 masquées** : les routes agent, planification et conversations, ainsi qu'un
  gestionnaire global d'exceptions, renvoient un message générique
  (`Erreur interne du serveur. Veuillez réessayer plus tard.`) sans détail technique ; le
  détail reste dans les logs, corrélé par `request_id`.
- **Request ID** : chaque réponse porte `X-Request-ID` (identifiant client sûr réutilisé ou
  UUID généré) ; le gestionnaire global renvoie aussi `request_id` dans le corps JSON.
- **Limitation de débit** : fenêtre glissante en mémoire sur `/api/*`, activée par défaut
  (`RATE_LIMIT_REQUESTS=120` par `RATE_LIMIT_WINDOW_SECONDS=60` et par IP cliente). En
  dépassement : HTTP 429, en-tête `Retry-After` et en-têtes `X-RateLimit-*`. Les sondes
  `/health*` ne sont pas limitées. Ce compteur est mono-processus ; derrière plusieurs
  workers, prévoir un stockage partagé (Redis ou reverse proxy).
- **Logs** : journalisation d'accès corrélée au `request_id`, format lisible par défaut ou
  JSON structuré avec `LOG_JSON=true`, niveau réglable via `LOG_LEVEL` ; `diagnose=False`
  pour ne pas journaliser les variables locales.
- **SSRF sur les connecteurs tarifaires** : seules les URL `http(s)` publiques sont acceptées
  (ports 80/443, sans identifiants), les noms locaux et IP non globales sont rejetés, le DNS
  est résolu et toutes les adresses doivent être publiques, les redirections sont suivies
  manuellement (3 sauts maximum) avec revalidation de chaque cible, et la taille des
  réponses est bornée.
- **Timeouts et résilience réseau** : timeouts dédiés pour Nominatim/Overpass, OSRM et les
  connecteurs tarifaires ; les pannes réseau sont absorbées avec repli explicite ou valeur
  nulle, jamais avec un prix inventé.

## Conversations, planification, budget et cartes

Le frontend propose quatre espaces complémentaires dans la barre latérale :

- **Tableau de bord** : statistiques personnelles (conversations, messages, itinéraires,
  destinations), activités récentes, conversations récentes et aperçu du dernier itinéraire
  avec carte et budget ;
- **Assistant** : conversation libre avec l'agent, enrichie d'une carte interactive, de
  l'itinéraire jour par jour et du rapport budgétaire lorsqu'ils sont disponibles ;
- **Planification** : formulaire structuré (destination, durée, budget, devise, préférences,
  contraintes) qui génère un itinéraire complet, sa carte Folium/OpenStreetMap, son budget et
  des alternatives en cas de dépassement ;
- **Budget** : rapport du dernier séjour (prix explicites, estimation indicative, budget
  défini, budget restant, ventilation par catégorie, éléments sans prix) et formulaire
  d'estimation rapide.

L'onglet **Assistant** inclut la liste des conversations personnelles (création, reprise,
suppression), la sauvegarde automatique des messages, le contexte conversationnel transmis à
LangGraph/Gemini pour les questions de suivi, la modification ciblée du programme
(« Remplace le restaurant du deuxième jour ») et l'isolation stricte des conversations et
des `thread_id` (`user:{user_id}:conversation:{conversation_id}`).

Les cartes sont construites avec **Folium** sur des tuiles **OpenStreetMap** : marqueurs
colorés par catégorie, légende, popups détaillés (adresse, horaires, prix, provenance,
source), contrôle des calques et tracés des déplacements de chaque journée.

Chaque tour d'agent est centralisé dans `backend/api/agent_turn.py` ; les messages assistant
conservent les détails structurés (`program`, `budget_report`, `budget_validation`,
`budget_alternatives`, `places`, `steps`, `entities`, `thread_id`) pour être restitués à la
reconnexion.

### Devises et budget

- Devises supportées : `MAD`, `EUR`, `USD`, `GBP`, `CHF`, `CAD` (source unique :
  `SUPPORTED_CURRENCIES` dans `tools/budget.py`), avec symboles/alias reconnus (`€`, `£`,
  `$`, `C$`, `DHS`, `CHF`, etc.) normalisés par `normalize_currency`.
- Les outils stricts (`calculate_trip_budget`, `parse_price`, connecteurs tarifaires)
  refusent une devise absente ou inconnue ; aucun code `EUR` implicite n'est inventé.
- Les nœuds conversationnels utilisent un défaut explicite `DEFAULT_CURRENCY = "MAD"`
  (`resolve_currency`) lorsque l'utilisateur ne précise pas de devise.
- Aucune conversion de devise sans taux officiel : un prix dans une autre devise n'est pas
  additionné au budget cible.
- `calculate_trip_budget` distingue les prix explicites (`known_total`), les éléments sans
  prix (`missing_price_items`) et l'estimation indicative séparée
  (`indicative_estimate`, `indicative_status`).
- La planification garde les prix sourcés séparés et affiche un total approximatif pédagogique :
  hébergement 500 MAD/chambre/nuit (2 voyageurs/chambre), restauration 80 MAD/voyageur/
  jour pour un repas, activité 100 MAD/voyageur/visite, transport 25 MAD/voyageur/jour et
  autres dépenses 50 MAD/voyageur/jour. Elle utilise la durée et le nombre de voyageurs,
  reste marquée non sourcée et ne change jamais le total strict, les estimations Tavily ni
  le statut de validation. Le solde approximatif suit budget défini moins total approximatif.
  Une autre monnaie nécessite un taux de conversion disponible.
- Chaque prix peut porter sa provenance : `price_source`, `price_source_name`,
  `price_source_url`, `price_retrieved_at`, `price_reliability` (`official`,
  `official_website`, `open_data`, `declared`, `unverified`, `free_mode`).

## Agent autonome LangGraph et mémoire

Le graphe compilé (`ai_agent/graph.py`) orchestre un agent complet :

```text
understand_request -> detect_intent
    ├─ clarification (information indispensable manquante) -> END
    ├─ general (hors périmètre)                            -> END
    └─ plan_tools -> execute_tool (boucle sur les outils)
                  -> organize_results -> respond -> END
```

- `detect_intent` analyse la demande (règles + Gemini structuré), extrait les entités
  (destination, durée, budget, devise, intérêts, contraintes), fusionne avec la mémoire du
  thread et détecte les demandes de modification ciblée.
- `plan_tools` sélectionne de façon déterministe et explicable les outils utiles (un ou
  plusieurs à la fois) : `search_tourist_places`, `search_restaurants`,
  `search_accommodations`, `search_activities`, `calculate_trip_budget`.
- `execute_tool` exécute les outils un par un, gère les erreurs et accumule les
  résultats/sources sans inventer de prix, d'horaire ou de disponibilité.
- `organize_results` construit ou met à jour le programme jour par jour, applique les
  modifications (remplacement, ajout, suppression), enrichit les tarifs officiels, attache
  les trajets et coûts de transport, valide le budget et propose des alternatives si
  nécessaire.
- `respond_node` rédige la réponse finale avec les sources, ou bascule sur une réponse
  déterministe si le LLM est indisponible ; les appels LLM inutiles sont évités.
- `clarification` pose une question précise sans lancer d'outil lorsque la destination, le
  programme, le jour ou l'élément à modifier manque.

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

La route `POST /api/conversations/{id}/messages` passe automatiquement le `thread_id` isolé
par utilisateur et le checkpointer SQLAlchemy. La suppression d'une conversation efface aussi
ses checkpoints.

## Outils de recherche touristique

Quatre outils indépendants sont exposés à l'agent et exploitent en priorité OpenStreetMap
via Overpass API, avec repli automatique sur Nominatim :

| Outil | Usage | Paramètres principaux |
| --- | --- | --- |
| `search_tourist_places` | monuments, musées, sites historiques, attractions, jardins/parcs | `destination`, `limit`, `radius_meters` |
| `search_restaurants` | restaurants, cafés et lieux de restauration | `destination`, `cuisine`, `limit`, `radius_meters` |
| `search_accommodations` | hôtels, auberges, campings, hébergements | `destination`, `limit`, `radius_meters` |
| `search_activities` | activités culturelles, sportives et de loisirs | `destination`, `interests`, `limit`, `radius_meters` |

Chaque fonction retourne un `ToolResult` Pydantic sérialisable (`as_dict()`), au format JSON
commun :

```json
{
  "tool": "search_tourist_places",
  "destination": "Marrakech",
  "retrieved_at": "2026-12-21T10:00:00Z",
  "status": "ok",
  "count": 1,
  "results": [
    {
      "name": "Jardin Majorelle",
      "category": "attraction",
      "latitude": 31.641,
      "longitude": -8.003,
      "city": "Marrakech",
      "price": null,
      "price_currency": null,
      "price_source": null,
      "price_source_name": null,
      "price_source_url": null,
      "price_retrieved_at": null,
      "price_reliability": null,
      "source": "openstreetmap",
      "source_name": "OpenStreetMap (Overpass)",
      "source_url": "https://www.openstreetmap.org/node/123"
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

Les champs optionnels restent `null` : aucun prix, horaire ou disponibilité n'est inventé.
`status` vaut `ok`, `empty` ou `error` (destination invalide, rayon hors limites, géocodage
ou source indisponible). La normalisation des catégories reconnaît notamment `museum`,
`monument`, `garden` et `park`.

### Utilisation avec LangGraph et Gemini

```python
from tools.langchain_tools import TOURISM_TOOLS, bind_tools, build_tool_node
from tools.search_tools import search_accommodations

result = search_accommodations("Marrakech", limit=5)
print(result.as_dict())

llm_with_tools = bind_tools(llm)
tool_node = build_tool_node()
```

### Exemples de demandes

- « Que visiter à Marrakech ? » → `search_tourist_places`
- « Où manger marocain à Lyon ? » → `search_restaurants`
- « Hôtels à Marrakech » → `search_accommodations`
- « Activités culturelles à Marrakech » → `search_activities`

## Routage OSRM, trajets et coûts de transport

- `tools/routing.py` interroge OSRM pour les modes `foot`, `bike` et `car` (URLs
  configurables `ROUTING_FOOT_URL`, `ROUTING_BIKE_URL`, `ROUTING_CAR_URL`) avec un seul
  appel par journée, cache TTL, temporisation d'usage raisonnable et disjoncteur en cas de
  panne.
- En cas de désactivation (`ROUTING_ENABLED=false`), d'erreur réseau ou de coordonnées
  invalides, un repli haversine est produit avec `is_estimate=True`, `status` à `fallback` ou
  `unavailable` et une note explicite : il n'est jamais présenté comme une mesure réelle.
- `build_itinerary` répartit équitablement les lieux uniques sur les jours (sans répétition
  cyclique), trie les étapes par proximité et n'attribue restaurant, hébergement et activité
  qu'aux jours disponibles, une seule fois chacun.
- Les coûts de transport sont gratuits pour la marche (`free_mode`), sinon uniquement issus
  d'un tarif officiel configuré (`per_trip`, `per_km`, `per_person`). Aucun coût n'est
  inventé si le tarif manque.
- L'optimiseur budgétaire remplace un élément par une alternative moins chère, recalcule
  les trajets et coûts de transport, met à jour le total réellement dépensé
  (`after_total`) et trace l'opération dans `optimization_history`.

## Tarifs officiels et provenance des prix

Les connecteurs tarifaires et de change indépendants de Gemini sont :

1. **Flux tarifaires officiels** (`OFFICIAL_TARIFF_FEEDS`) : fichiers locaux ou URL
   publiques JSON/CSV séparés par des virgules ou retours à la ligne. Chaque entrée fournit
   un nom, un prix, une devise explicite (ou une valeur gratuite reconnue), une URL source
   publique et éventuellement une date de validité, une catégorie, une destination, un mode
   et une unité. Les entrées expirées, non sourcées ou en devise inconnue sont ignorées.
   Une source de réservation/API peut recevoir `destination`, `currency`, `check_in`,
   `check_out` et `adults` via des placeholders URL, par exemple
   `https://provider.example/rates?city={destination}&from={check_in}&to={check_out}`.
   `OFFICIAL_TARIFF_API_KEY` est transmis en Bearer si le fournisseur utilise ce schéma.
   Une entrée marquée `reliability: "estimated"` reste une estimation sourcée, jamais
   un tarif confirmé. Chaque entrée doit conserver sa `source_url` réelle.
2. **Sites officiels** : pour un lieu sans prix, lecture des offres structurées JSON-LD
   (`schema.org Offer`) ou des balises meta `product:price:amount` /
   `product:price:currency`, avec cache et limite `OFFICIAL_TARIFF_MAX_LOOKUPS`.
3. **Amadeus Hotel Search** (`tools/amadeus.py`) : recherche OAuth en production
   d'offres d'hôtels par géocode et dates, adultes et devise; le nom est rapproché
   strictement avant d'attacher le total d'une chambre. L'environnement test est
   exclu des prix utilisateur.
4. **Change vers MAD** (`tools/exchange_rates.py`) : ExchangeRate-API Open Access
   (quotidien, sans clé), ou Open Exchange Rates (horaire avec App ID configuré).

Les tarifs obtenus sont attachés au lieu avec leur provenance, leur statut et leur date de
récupération. Pour un hébergement avec dates, une offre statique « à partir de » sur le site
ne remplace pas un tarif de séjour : un flux date-dépendant est nécessaire. La lecture des
sites et flux distants passe par le contrôle SSRF décrit plus haut.

## Base de données et migrations Alembic

SQLAlchemy gère les tables `places`, `users`, `user_sessions`, `user_history`,
`conversations`, `conversation_messages`, `agent_checkpoints`,
`agent_checkpoint_blobs` et `agent_checkpoint_writes`. PostgreSQL est la cible de
production ; SQLite reste pratique en développement et pour les tests.

L'URL de connexion utilise `DATABASE_URL` si elle est valide, sinon elle est reconstruite à
partir de `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` et `DB_PASSWORD` (utile si le mot de
passe contient `@` ou `:`).

### Migrations Alembic

La configuration se trouve dans `alembic.ini` (sans secret : l'URL provient de
l'application) et `migrations/` ; la migration initiale reflète les modèles SQLAlchemy.

```bash
# Appliquer le schéma à jour
.venv/bin/alembic upgrade head

# Vérifier qu'aucun écart n'existe entre modèles et schéma
.venv/bin/alembic check

# Après modification des modèles : générer une révision
.venv/bin/alembic revision --autogenerate -m "description du changement"
```

En développement avec SQLite, `alembic upgrade head` fonctionne aussi (mode batch activé).
`init_db()` / `Base.metadata.create_all()` reste utilisé par les scripts et les tests, mais
Alembic est la référence pour faire évoluer un schéma PostgreSQL.

### Migration des données SQLite vers PostgreSQL

Le script idempotent `scripts/migrate_sqlite_to_postgres.py` copie les données table par
table, conserve les identifiants, dates, JSON et octets, ignore les lignes déjà présentes et
réaligne les séquences PostgreSQL :

```bash
# Simulation sans écriture
.venv/bin/python scripts/migrate_sqlite_to_postgres.py \
  --sqlite data/smart_tourism.db --target-url "$DATABASE_URL" --dry-run

# Migration réelle
.venv/bin/python scripts/migrate_sqlite_to_postgres.py \
  --sqlite data/smart_tourism.db --target-url "$DATABASE_URL"
```

Ordre recommandé avec Alembic : appliquer d'abord `alembic upgrade head` sur la base cible,
puis copier les données avec le script. Si le schéma a été créé par l'ancien script sans
Alembic, exécuter `alembic stamp head` pour aligner le suivi des migrations.

## Collecte et préparation des données (Phase 2)

Le pipeline collecte des lieux touristiques depuis OpenStreetMap avec des services gratuits
et sans abonnement :

1. géocodage de la ville via Nominatim ;
2. interrogation d'Overpass API (`tourism`, `historic`, `leisure`) avec timeout, circuit
   breaker et repli sur les autres instances ;
3. en cas d'échec ou d'absence de résultat Overpass, repli automatique sur la recherche POI
   bornée Nominatim (catégories touristiques, hébergements exclus) avec rotation des
   mots-clés pour éviter la saturation par une seule catégorie ;
4. normalisation des champs (nettoyage des espaces, valeurs vides/génériques remplacées par
   `null`, coordonnées validées, catégories harmonisées) ;
5. déduplication par identité OSM (`osm_type` + `osm_id`) ou par nom + ville + position
   proche, en fusionnant les informations manquantes ;
6. stockage en base PostgreSQL (table `places`, clé unique `dedupe_key`) : un lieu déjà
   présent est mis à jour sans jamais effacer une information existante ;
7. export JSON brut horodaté dans `data/raw/` et normalisé dans `data/processed/`.

Chaque lieu normalisé contient : `name`, `category`, `latitude`, `longitude`, `city`,
`address`, `description`, `opening_hours`, `website`, `cuisine`, `price`, `price_currency`,
`availability`, `source`, `source_name`, `source_url`, `retrieved_at`, `osm_type` et `osm_id`,
ainsi que les champs de provenance de prix lorsqu'un tarif est présent.

### Commandes

```bash
# Créer les tables locales
python -m tools.cli init-db

# Collecter, normaliser, exporter et enregistrer les lieux d'une ville
python -m tools.cli collect --city Marrakech --limit 50

# Consulter les lieux enregistrés
python -m tools.cli list --city Marrakech --limit 20
```

### Résilience Overpass et Nominatim

```bash
# Timeout par instance Overpass en secondes (5 s par défaut)
OVERPASS_TIMEOUT_SECONDS=5

# Désactiver Overpass et utiliser directement le repli Nominatim
OVERPASS_ENABLED=false

# Timeout HTTP général (Nominatim, géocodage) en secondes (15 s par défaut)
HTTP_TIMEOUT_SECONDS=15
```

Lorsqu'Overpass est désactivé ou indisponible, la collecte bascule automatiquement sur la
recherche POI Nominatim, sans bloquer l'API.

## Variables d'environnement

Toutes les variables sont lues depuis `.env` via `pydantic-settings` (les variables
d'environnement ont priorité). Les valeurs par défaut de `Settings` sont indiquées ci-dessous.

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `APP_NAME` | `Smart Tourism AI` | Nom de l'application |
| `APP_ENV` | `development` | Environnement ; `production`/`prod` force le cookie `Secure` |
| `DEBUG` | `false` | Mode debug |
| `API_HOST` | `0.0.0.0` | Hôte conseillé pour uvicorn (`127.0.0.1` dans l'exemple) |
| `API_PORT` | `8000` | Port conseillé pour uvicorn |
| `LOG_LEVEL` | `INFO` | Niveau des logs Loguru |
| `LOG_JSON` | `false` | Active les logs JSON structurés |
| `RATE_LIMIT_ENABLED` | `true` | Active la limitation de débit sur `/api/*` |
| `RATE_LIMIT_REQUESTS` | `120` | Nombre de requêtes autorisées par fenêtre et par IP |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Durée de la fenêtre glissante (secondes) |
| `GEMINI_API_KEY` | vide | Clé API Google Gemini (obligatoire pour l'agent LLM) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Modèle Gemini utilisé |
| `GEMINI_TEMPERATURE` | `0.2` | Température de génération |
| `TAVILY_API_KEY` | vide | Clé Tavily Search facultative; sans clé, les recherches OSM continuent seules |
| `TAVILY_ENABLED` | `true` | Active l'enrichissement Web Tavily lorsqu'une clé est configurée |
| `TAVILY_TIMEOUT_SECONDS` | `12.0` | Timeout des recherches Tavily |
| `TAVILY_CACHE_TTL_SECONDS` | `21600` | Durée du cache PostgreSQL et mémoire Tavily (6 h) |
| `TAVILY_MAX_RESULTS` | `8` | Nombre maximal de sources retournées par recherche |
| `TAVILY_SEARCH_DEPTH` | `basic` | Profondeur Tavily (`basic` ou `advanced`) |
| `AUTH_SESSION_DURATION_HOURS` | `24` | Durée de vie d'une session |
| `AUTH_COOKIE_NAME` | `smart_tourism_session` | Nom du cookie de session |
| `AUTH_COOKIE_SECURE` | `false` | Force `Secure` (forcé de toute façon en production) |
| `NOMINATIM_URL` | `https://nominatim.openstreetmap.org` | Base de l'API Nominatim |
| `OVERPASS_URL` | `https://overpass-api.de/api/interpreter` | Point d'entrée Overpass |
| `NOMINATIM_USER_AGENT` | `SmartTourismAI/0.1 (educational project)` | User-Agent des requêtes OSM |
| `HTTP_TIMEOUT_SECONDS` | `15.0` | Timeout HTTP général (Nominatim/géocodage) |
| `OVERPASS_ENABLED` | `true` | Active Overpass (sinon repli Nominatim) |
| `OVERPASS_TIMEOUT_SECONDS` | `5.0` | Timeout par instance Overpass |
| `OVERPASS_RADIUS_METERS` | `3000` | Rayon de recherche par défaut |
| `TOURISM_MAX_RADIUS_METERS` | `15000` | Rayon maximal accepté pour la recherche |
| `ROUTING_ENABLED` | `true` | Active le routage OSRM (sinon estimation haversine) |
| `ROUTING_CAR_URL` | `https://router.project-osrm.org` | Base OSRM profil voiture |
| `ROUTING_FOOT_URL` | `https://routing.openstreetmap.de/routed-foot` | Base OSRM profil piéton |
| `ROUTING_BIKE_URL` | `https://routing.openstreetmap.de/routed-bike` | Base OSRM profil vélo |
| `ROUTING_TIMEOUT_SECONDS` | `4.0` | Timeout d'un appel OSRM |
| `ROUTING_CACHE_TTL_SECONDS` | `21600` | Durée du cache de routage (6 h) |
| `ROUTING_COOLDOWN_SECONDS` | `60.0` | Durée du disjoncteur après panne OSRM |
| `DEFAULT_TRAVEL_MODE` | `foot` | Mode de déplacement par défaut (`foot`, `bike`, `car`) |
| `OFFICIAL_TARIFFS_ENABLED` | `true` | Active les connecteurs tarifaires officiels |
| `OFFICIAL_TARIFF_FEEDS` | vide | Flux JSON/CSV ou fichiers locaux séparés par `,`/retours ligne |
| `OFFICIAL_TARIFF_API_KEY` | vide | Jeton Bearer facultatif pour les flux d'API configurés |
| `AMADEUS_API_KEY` / `AMADEUS_API_SECRET` | vides | Identifiants OAuth client-credentials pour Hotel Search |
| `AMADEUS_ENVIRONMENT` | `test` | `test` ou `production` (les données de test ne sont pas des prix réels) |
| `OPENEXCHANGERATES_APP_ID` | vide | App ID Open Exchange Rates (heure); sans clé, repli quotidien ExchangeRate-API Open Access |
| `OFFICIAL_TARIFF_TIMEOUT_SECONDS` | `4.0` | Timeout de lecture des flux/sites officiels |
| `OFFICIAL_TARIFF_CACHE_TTL_SECONDS` | `21600` | Durée de cache des tarifs (6 h) |
| `OFFICIAL_TARIFF_MAX_LOOKUPS` | `4` | Nombre maximal de sites officiels lus par programme |
| `DB_HOST` | `localhost` | Hôte PostgreSQL (si `DATABASE_URL` absent/invalide) |
| `DB_PORT` | `5432` | Port PostgreSQL |
| `DB_NAME` | `smart_tourism` | Nom de la base |
| `DB_USER` | `postgres` | Utilisateur PostgreSQL |
| `DB_PASSWORD` | vide | Mot de passe PostgreSQL |
| `DATABASE_URL` | vide | URL SQLAlchemy complète ; SQLite accepté tel quel |
| `API_URL` | `http://localhost:8000` | **Frontend uniquement** : URL de l'API |
| `RUN_LIVE_TESTS` | désactivé | **Tests uniquement** : `1` active le test réel Gemini |
| `PYTHON` | `.venv/bin/python` ou `python3` | **scripts/check.sh** : interpréteur à utiliser |

### Connecteurs réels et ordre de repli

- **Recherche Web Tavily** : les recherches OSM conservent les coordonnées et
  identifiants géographiques. Tavily complète les catégories avec des extraits
  tarifaires récents, des URL et l'horodatage de récupération. Les résultats
  sont dédupliqués et un prix n'est associé à un lieu que si le nom exact est
  retrouvé dans la source et qu'un montant, une devise et un contexte tarifaire
  sont explicites. Les tarifs à source unique restent `unverified`; des sources
  concordantes restent des estimations `cross_checked`, jamais des prix
  confirmés. Les sources contradictoires n'alimentent pas le calcul du budget.
  Les prix issus de flux/connecteurs officiels validés gardent leur statut
  distinct. Les réponses Tavily sont d'abord recherchées dans la table
  PostgreSQL `tavily_search_cache`, puis en mémoire. La clé est une empreinte
  SHA-256 de la requête, de la limite et de la profondeur; le texte de la
  requête n'est pas conservé dans le contenu du cache. Celui-ci garde le statut,
  l'horodatage, les résultats (titre, URL, extrait, score et date de publication)
  et les erreurs. Il expire selon `TAVILY_CACHE_TTL_SECONDS` et évite les appels
  répétés après un redémarrage. Les erreurs Tavily ne sont pas mises en cache.

- **Hébergement** : les flux tarifaires configurés et les sites officiels sont
  prioritaires. Avec `AMADEUS_API_KEY` et `AMADEUS_API_SECRET`, une offre
  Amadeus est ensuite recherchée pour l'hôtel correspondant, les dates, le
  nombre d'adultes et une chambre. La somme renvoyée est le total du séjour;
  aucune donnée de l'environnement test n'est présentée comme prix réel.
- **Restaurants, activités et transports** : il n'existe pas d'API publique
  universelle qui fournisse les tarifs effectivement applicables à chaque
  prestataire. Configurez les API/flux des opérateurs dans
  `OFFICIAL_TARIFF_FEEDS`; les URL acceptent `{destination}`, `{currency}`,
  `{check_in}`, `{check_out}`. Une ligne doit fournir `name`, `category`,
  `price`, `currency`, `source_name`, `source_url`; elle peut aussi fournir
  `mode`, `unit`, `reliability`, `retrieved_at`. Si une API ne retourne pas
  de tarif, le prix reste indisponible. Google Places `priceLevel` n'est pas
  un tarif unitaire et n'est donc pas transformé en prix de repas ou de ticket.
- **Change** : les tarifs explicites en EUR, USD, GBP, CHF ou CAD sont
  convertis en MAD à partir d'ExchangeRate-API Open Access (cours mis à jour
  quotidiennement). `OPENEXCHANGERATES_APP_ID` active Open Exchange Rates et
  ses mises à jour horaires. Le montant d'origine, le taux, la source et
  l'heure du cours restent traçables; en cas de panne, la ligne reste
  indisponible pour un total MAD. L'attribution requise par l'offre Open
  Access est affichée dans la source liée au taux.

Les fournisseurs sont optionnels. Pour vérifier une vraie offre Amadeus,
configurez des identifiants autorisés dans `.env` et choisissez `production`;
les tests automatiques utilisent des réponses HTTP contrôlées et ne prétendent
pas prouver la disponibilité d'un tarif réel. Les paramètres de connexion et
la présence des clés doivent être fournis par les comptes fournisseurs.

## Tests, qualité et CI

```bash
# Vérification complète : Ruff, import de l'API et suite pytest
bash scripts/check.sh

# Équivalents détaillés
.venv/bin/ruff check . --exclude .venv
.venv/bin/python -c "from backend.main import app"
.venv/bin/python -m pytest -q
```

- Les tests sont **hors ligne par défaut** : Overpass, Nominatim, OSRM, les sites/flux
  tarifaires et Gemini sont mockés, désactivés ou simulés ; aucun appel réseau réel n'est
  effectué (le test Gemini réel est ignoré sauf `RUN_LIVE_TESTS=1`).
- Couverture notable : graphe et mémoire, outils de recherche, normalisation, pipeline,
  routage OSRM/estimations, tarifs officiels et protection SSRF, devises et budget,
  construction d'itinéraires et optimisation avec recalcul transport, API/auth/profil,
  conversations, planification, tableau de bord, frontend, sécurité (request-id, rate
  limiting, erreurs 500, cookie production, healthcheck DB), migration Alembic.
- CI GitHub Actions : `.github/workflows/ci.yml` installe les dépendances sous Python 3.12
  et exécute `bash scripts/check.sh` à chaque push sur `main` et pull request.

Test réel Gemini (optionnel, réseau requis) :

```bash
RUN_LIVE_TESTS=1 .venv/bin/python -m pytest tests/test_llm.py
```

## API

- `GET /health` : liveness de l'API
- `GET /health/db` : readiness avec vérification de la base de données (200/503)
- `POST /api/auth/signup` / `POST /api/auth/login` / `POST /api/auth/logout` :
  authentification
- `GET /api/auth/me` / `PATCH /api/auth/me` / `POST /api/auth/change-password` : profil et
  sécurité
- `POST /api/agent/ask` : demande en langage naturel (`{"query": "..."}`)
- `GET /api/agent/llm-check` : diagnostic de connexion Gemini
- `POST /api/planning/plan` / `POST /api/planning/budget` / `GET /api/planning/latest` :
  planification et budget
- `GET /api/dashboard` : tableau de bord personnel
- `POST /api/conversations` / `GET /api/conversations` / `GET /api/conversations/{id}` /
  `DELETE /api/conversations/{id}` / `POST /api/conversations/{id}/messages` : conversations
- `GET /api/history` / `GET /api/history/{id}` / `DELETE /api/history/{id}` : historique
  personnel
- Documentation interactive Swagger : `http://localhost:8000/docs`

Toutes les requêtes `/api/*` renvoient les en-têtes de limitation de débit et
`X-Request-ID` ; les erreurs 429 et 500 sont documentées ci-dessus.

## Architecture

- `backend/main.py` : application FastAPI, gestionnaire d'erreurs global, sondes de santé
- `backend/core/config.py` : configuration centralisée (`.env`, `pydantic-settings`)
- `backend/core/errors.py` : messages d'erreur publics génériques
- `backend/core/http_middleware.py` : request-id, rate limiting et journalisation d'accès
- `backend/core/rate_limit.py` : limiteur en mémoire à fenêtre glissante
- `backend/core/logging.py` : configuration Loguru texte/JSON
- `backend/core/security.py` : hachage Argon2id et jetons de session
- `backend/database/models.py` : modèles SQLAlchemy des tables et checkpoints
- `backend/database/session.py` : moteur/sessions PostgreSQL ou SQLite
- `backend/database/auth_repository.py` : utilisateurs, sessions et historique personnel
- `backend/database/conversation_repository.py` : conversations, messages et isolation
- `backend/database/repository.py` : enregistrement (upsert) et lecture des lieux
- `backend/api/routes_agent.py` : routes de l'agent
- `backend/api/routes_auth.py` : inscription, connexion, déconnexion, profil et mot de passe
- `backend/api/routes_planning.py` : planification de séjour et estimation budgétaire
- `backend/api/routes_dashboard.py` : tableau de bord personnel
- `backend/api/agent_turn.py` : exécution et persistance centralisées d'un tour d'agent
- `backend/api/routes_conversations.py` : conversations et appels contextualisés à l'agent
- `backend/api/routes_history.py` : consultation et suppression de l'historique personnel
- `backend/api/dependencies.py` : résolution de l'utilisateur authentifié
- `backend/schemas/` : schémas Pydantic agent, planification, tableau de bord, auth,
  conversations
- `ai_agent/graph.py` : graphe LangGraph, routages conditionnels, cache par checkpointer
- `ai_agent/state.py` : état partagé LangGraph, intentions et marqueur de remise à zéro
- `ai_agent/intent.py` : compréhension des demandes (règles + LLM structuré), entités,
  devises et modifications
- `ai_agent/memory.py` : checkpointer SQLAlchemy persistant, `thread_id` isolé, suppression
  des threads
- `ai_agent/context.py` : nettoyage et mise en forme de l'historique des échanges
- `ai_agent/llm.py` : accès Gemini et test de connexion
- `ai_agent/nodes/` : nœuds de l'agent (compréhension, planner, tool executor, organizer,
  responder, clarification, outils spécialisés)
- `tools/budget.py` : devises supportées, normalisation, analyse des prix, calcul budgétaire
- `tools/routing.py` : routage OSRM réel, cache, disjoncteur et estimation haversine
- `tools/tariffs.py` : flux tarifaires officiels, sites officiels, provenance, garde SSRF
- `tools/search_tools.py` : quatre outils publics au format JSON commun (`ToolResult`)
- `tools/langchain_tools.py` : déclarations `@tool`, `ToolNode` et liaison Gemini
- `tools/models.py` : modèles communs `Place`, `GeoPoint`, `ToolSource`, `ToolResult`
- `tools/normalization.py` : nettoyage, validation, catégories et déduplication des lieux
- `tools/geocoding.py` : géocodage Nominatim et recherche POI bornée (repli)
- `tools/overpass.py` : recherche de lieux OpenStreetMap (Overpass API)
- `tools/tourism.py` : fonctions haut niveau de récupération des lieux
- `tools/collector.py` : collecte des lieux d'une ville (Overpass + repli Nominatim)
- `tools/exporter.py` : export JSON dans `data/raw/` et `data/processed/`
- `tools/pipeline.py` : pipeline collecte → normalisation → export → base
- `tools/cli.py` : interface en ligne de commande de collecte et consultation
- `planner/itinerary.py` : construction d'itinéraires, étapes, trajets et coûts transport
- `planner/budget.py` : rapport budgétaire de planification
- `planner/optimizer.py` : alternatives et optimisation avec recalcul des coûts
- `planner/validator.py` : validation du rapport budgétaire
- `frontend/app.py` : application Streamlit (Login, Sign Up, Tableau de bord, Assistant,
  Planification, Budget, Mon espace)
- `frontend/api_client.py` : client HTTP du frontend vers l'API
- `frontend/views/` : pages et barre latérale des conversations
- `frontend/components/` : cartes Folium/OpenStreetMap, itinéraire, budget, copie, feedback,
  icônes
- `migrations/` + `alembic.ini` : migrations Alembic
- `scripts/check.sh` : lint + import API + tests (utilisé aussi par la CI)
- `scripts/migrate_sqlite_to_postgres.py` : copie idempotente des données SQLite vers
  PostgreSQL
- `.github/workflows/ci.yml` : CI GitHub Actions

## Artefacts locaux exclus du dépôt

Les éléments suivants restent sur le poste de travail et ne sont pas versionnés :

- `.env` (secrets), bases locales `data/smart_tourism.db` / `data/*.sqlite*`,
  `data/backup/`, exports `data/raw/*` et `data/processed/*` (hors `.gitkeep`) ;
- rapports `.docx` et dossier `docx_extract/` ;
- scripts ponctuels d'audit/rapport `audit_smart_tourism.py` et `generate_report.py` ;
- environnements virtuels, caches, logs et artefacts de build.

Le dépôt ne contient donc aucun secret, aucune base SQLite ni document `.docx`.
