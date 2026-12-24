"""Middleware HTTP transversal : request-id, débit et journalisation."""

from __future__ import annotations

import re
import time
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from loguru import logger

from backend.core.config import get_settings
from backend.core.errors import RATE_LIMIT_DETAIL
from backend.core.rate_limit import get_rate_limiter

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def resolve_request_id(value: str | None) -> str:
    """Réutilise un identifiant client sûr ou en génère un nouveau."""
    candidate = (value or "").strip()
    if candidate and _REQUEST_ID_PATTERN.fullmatch(candidate):
        return candidate
    return uuid4().hex


def get_request_id(request: Request) -> str:
    """Retourne l'identifiant de corrélation attaché à la requête."""
    return str(getattr(request.state, "request_id", "") or "")


def _client_key(request: Request) -> str:
    client = request.client
    return client.host if client and client.host else "unknown"


async def request_context_middleware(request: Request, call_next):
    """Ajoute un request-id, applique le rate limiting et journalise l'accès."""
    request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
    request.state.request_id = request_id
    settings = get_settings()
    rate_decision = None
    if settings.rate_limit_enabled and request.url.path.startswith("/api/"):
        rate_decision = get_rate_limiter().check(
            _client_key(request),
            limit=settings.rate_limit_requests,
            window_seconds=settings.rate_limit_window_seconds,
        )
        if not rate_decision.allowed:
            logger.bind(request_id=request_id).warning(
                "Requête limitée: {} {} client={} retry_after={}s",
                request.method,
                request.url.path,
                _client_key(request),
                rate_decision.retry_after,
            )
            return JSONResponse(
                status_code=429,
                content={"detail": RATE_LIMIT_DETAIL},
                headers={
                    REQUEST_ID_HEADER: request_id,
                    "Retry-After": str(rate_decision.retry_after),
                    "X-RateLimit-Limit": str(rate_decision.limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

    started_at = time.perf_counter()
    with logger.contextualize(request_id=request_id):
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "Erreur non gérée: {} {} client={}",
                request.method,
                request.url.path,
                _client_key(request),
            )
            raise
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        response.headers[REQUEST_ID_HEADER] = request_id
        if rate_decision is not None:
            response.headers["X-RateLimit-Limit"] = str(rate_decision.limit)
            response.headers["X-RateLimit-Remaining"] = str(rate_decision.remaining)
        logger.info(
            "Accès HTTP: {} {} status={} duration_ms={} client={}",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            _client_key(request),
        )
        return response
