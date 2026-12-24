"""Limitation de débit en mémoire par fenêtre glissante.

Adapté à un déploiement mono-processus (développement, démonstration, tests).
Derrière plusieurs workers ou instances, chaque processus possède son propre
compteur : un stockage partagé (Redis) serait alors nécessaire.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from math import ceil


@dataclass(frozen=True)
class RateLimitDecision:
    """Résultat d'un contrôle de débit."""

    allowed: bool
    limit: int
    remaining: int
    retry_after: int = 0


class SlidingWindowRateLimiter:
    """Compteur thread-safe de requêtes par clé sur une fenêtre glissante."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: float,
        now: float | None = None,
    ) -> RateLimitDecision:
        limit = max(1, int(limit))
        window = max(1.0, float(window_seconds))
        current = time.monotonic() if now is None else float(now)
        threshold = current - window
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= threshold:
                hits.popleft()
            if len(hits) >= limit:
                retry_after = max(1, ceil(hits[0] + window - current))
                return RateLimitDecision(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    retry_after=retry_after,
                )
            hits.append(current)
            return RateLimitDecision(
                allowed=True,
                limit=limit,
                remaining=max(0, limit - len(hits)),
            )

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_limiter = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    """Retourne le limiteur partagé de l'application."""
    return _limiter


def reset_rate_limiter() -> None:
    """Vide les compteurs (utile aux tests et redémarrages)."""
    _limiter.reset()
