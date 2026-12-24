"""Conversion de devises vers MAD avec le flux Open Exchange Rates.

Le connecteur est désactivé sans App ID. Il ne retourne jamais de taux de
repli : en cas d'échec, le montant d'origine doit rester non converti.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from loguru import logger

from backend.core.config import get_settings

API_URL = "https://openexchangerates.org/api/latest.json"
OPEN_API_URL = "https://open.er-api.com/v6/latest/USD"
_CACHE: tuple[float, datetime, dict[str, float]] | None = None
_LOCK = threading.Lock()
_CACHE_TTL_SECONDS = 3600


def reset_exchange_rate_cache() -> None:
    """Vide le cache, notamment pour les tests."""
    global _CACHE
    with _LOCK:
        _CACHE = None


def _latest_rates() -> tuple[datetime, dict[str, float]] | None:
    global _CACHE
    settings = get_settings()
    app_id = settings.openexchangerates_app_id.strip()

    now = time.monotonic()
    with _LOCK:
        if _CACHE and _CACHE[0] > now:
            return _CACHE[1], _CACHE[2]

    try:
        response = httpx.get(
            API_URL if app_id else OPEN_API_URL,
            params=(
                {"app_id": app_id, "symbols": "MAD,EUR,USD,GBP,CAD,CHF"}
                if app_id
                else None
            ),
            timeout=settings.official_tariff_timeout_seconds,
        )
        response.raise_for_status()
        payload: Any = response.json()
        base = payload.get("base") if isinstance(payload, dict) else None
        base = base or (payload.get("base_code") if isinstance(payload, dict) else None)
        if (
            not isinstance(payload, dict)
            or base != "USD"
            or (not app_id and payload.get("result") != "success")
        ):
            return None
        raw_rates = payload.get("rates")
        if not isinstance(raw_rates, dict):
            return None
        rates = {
            str(code).upper(): float(value)
            for code, value in raw_rates.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0
        }
        raw_timestamp = payload.get("timestamp", payload.get("time_last_update_unix"))
        timestamp = datetime.fromtimestamp(int(raw_timestamp), tz=UTC)
        if "USD" not in rates:
            rates["USD"] = 1.0
        if "MAD" not in rates:
            return None
    except (httpx.HTTPError, KeyError, TypeError, ValueError, OverflowError) as exc:
        logger.warning("Taux Open Exchange Rates indisponibles : {}", exc)
        return None

    ttl = _CACHE_TTL_SECONDS if app_id else 24 * 60 * 60
    with _LOCK:
        _CACHE = (time.monotonic() + ttl, timestamp, rates)
    return timestamp, rates


def convert_to_mad(amount: float, currency: str) -> dict[str, Any] | None:
    """Convertit un montant explicite vers MAD et retourne la provenance FX."""
    from tools.budget import normalize_currency

    normalized = normalize_currency(currency)
    if normalized is None or amount < 0:
        return None
    if normalized == "MAD":
        return {
            "amount": round(float(amount), 2),
            "currency": "MAD",
            "rate": 1.0,
            "source_name": "Aucune conversion nécessaire",
            "source_url": None,
            "retrieved_at": datetime.now(UTC).isoformat(),
        }
    latest = _latest_rates()
    if latest is None:
        return None
    retrieved_at, rates = latest
    source_rate = rates.get(normalized)
    mad_rate = rates.get("MAD")
    if source_rate is None or mad_rate is None:
        return None
    rate = mad_rate / source_rate
    return {
        "amount": round(float(amount) * rate, 2),
        "currency": "MAD",
        "rate": rate,
        "source_name": (
            "Open Exchange Rates (taux USD de référence)"
            if get_settings().openexchangerates_app_id.strip()
            else "ExchangeRate-API Open Access (mise à jour quotidienne)"
        ),
        "source_url": (
            API_URL
            if get_settings().openexchangerates_app_id.strip()
            else OPEN_API_URL
        ),
        "attribution_url": (
            None
            if get_settings().openexchangerates_app_id.strip()
            else "https://www.exchangerate-api.com"
        ),
        "retrieved_at": retrieved_at.isoformat(),
    }
