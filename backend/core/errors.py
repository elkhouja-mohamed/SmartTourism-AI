"""Messages d'erreur publics génériques de l'API.

Les détails techniques (exceptions, tracebacks, noms internes) restent dans
les journaux corrélés par ``request_id`` et ne sont jamais renvoyés au client.
"""

from __future__ import annotations

INTERNAL_ERROR_DETAIL = (
    "Erreur interne du serveur. Veuillez réessayer plus tard."
)
RATE_LIMIT_DETAIL = (
    "Trop de requêtes. Veuillez réessayer dans quelques instants."
)
HEALTH_DATABASE_UNAVAILABLE = {
    "status": "error",
    "database": "unavailable",
}
