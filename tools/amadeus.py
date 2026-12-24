"""Connecteur Amadeus Hotel Search (offres datées, données live).

Les identifiants API sont facultatifs et ne sont jamais remplacés par des
données de démonstration. Une réponse vide ou une absence d'identifiants
signifie simplement qu'aucun tarif Amadeus n'est disponible.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import urlencode

import httpx
from loguru import logger

from backend.core.config import get_settings
from tools.geocoding import geocode
from tools.normalization import normalize_name_key

_TOKEN: tuple[float, str] | None = None
_LOCK = threading.Lock()


def reset_amadeus_token_cache() -> None:
    """Vide le cache d'authentification pour les tests."""
    global _TOKEN
    with _LOCK:
        _TOKEN = None


def _base_url() -> str:
    return (
        "https://api.amadeus.com"
        if get_settings().amadeus_environment.strip().lower() == "production"
        else "https://test.api.amadeus.com"
    )


def _access_token() -> str | None:
    global _TOKEN
    settings = get_settings()
    client_id = settings.amadeus_api_key.strip()
    client_secret = settings.amadeus_api_secret.strip()
    if not client_id or not client_secret:
        return None
    now = time.monotonic()
    with _LOCK:
        if _TOKEN and _TOKEN[0] > now:
            return _TOKEN[1]
    try:
        response = httpx.post(
            f"{_base_url()}/v1/security/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=settings.official_tariff_timeout_seconds,
        )
        response.raise_for_status()
        payload: Any = response.json()
        token = payload.get("access_token") if isinstance(payload, dict) else None
        lifetime = int(payload.get("expires_in", 1800)) if isinstance(payload, dict) else 1800
        if not isinstance(token, str) or not token:
            return None
    except (httpx.HTTPError, TypeError, ValueError) as exc:
        logger.warning("Authentification Amadeus indisponible : {}", exc)
        return None
    with _LOCK:
        _TOKEN = (time.monotonic() + max(30, lifetime - 60), token)
    return token


def _get_json(path: str, *, token: str, params: dict[str, Any]) -> dict[str, Any] | None:
    settings = get_settings()
    try:
        response = httpx.get(
            f"{_base_url()}{path}",
            params=params,
            headers={"Authorization": f"Bearer {token}"},
            timeout=settings.official_tariff_timeout_seconds,
        )
        response.raise_for_status()
        payload: Any = response.json()
        return payload if isinstance(payload, dict) else None
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Connecteur Amadeus indisponible sur {} : {}", path, exc)
        return None


def _match_score(first: str, second: str) -> float:
    left = normalize_name_key(first)
    right = normalize_name_key(second)
    if not left or not right:
        return 0.0
    if left == right or left in right or right in left:
        return 1.0
    return SequenceMatcher(None, left, right).ratio()


def lookup_hotel_offer(
    hotel_name: str,
    *,
    destination: str,
    check_in_date: str,
    check_out_date: str,
    adults: int = 1,
    currency: str = "MAD",
    hotel_id: str | None = None,
) -> dict[str, Any] | None:
    """Recherche une offre réelle pour dates/adultes et hôtel précis.

    Amadeus propose un total d'offre pour l'ensemble du séjour (une chambre,
    adultes indiqués). La comparaison de noms est volontairement stricte :
    un établissement potentiellement différent ne reçoit jamais ce tarif.
    """
    if not hotel_name.strip() or not destination.strip():
        return None
    if get_settings().amadeus_environment.strip().lower() != "production":
        # Amadeus test inventory is sample data and must never become a user price.
        return None
    if not 1 <= int(adults) <= 9:
        return None
    if not check_in_date or not check_out_date or check_out_date <= check_in_date:
        return None
    token = _access_token()
    if token is None:
        return None

    point = geocode(destination)
    if point is None:
        return None
    hotels_payload = _get_json(
        "/v1/reference-data/locations/hotels/by-geocode",
        token=token,
        params={
            "latitude": point.latitude,
            "longitude": point.longitude,
            "radius": 20,
            "radiusUnit": "KM",
            "hotelSource": "ALL",
        },
    )
    hotels = hotels_payload.get("data") if hotels_payload else None
    if not isinstance(hotels, list):
        return None
    candidates = [hotel for hotel in hotels if isinstance(hotel, dict) and hotel.get("hotelId")]
    if hotel_id:
        selected = next((hotel for hotel in candidates if hotel.get("hotelId") == hotel_id), None)
    else:
        selected = max(
            candidates,
            key=lambda hotel: _match_score(hotel_name, str(hotel.get("name") or "")),
            default=None,
        )
        if selected and _match_score(hotel_name, str(selected.get("name") or "")) < 0.78:
            selected = None
    if selected is None:
        return None

    hotel_code = str(selected["hotelId"])
    params: dict[str, Any] = {
        "hotelIds": hotel_code,
        "adults": int(adults),
        "checkInDate": check_in_date,
        "checkOutDate": check_out_date,
        "roomQuantity": 1,
        "currency": currency.upper(),
    }
    offers_payload = _get_json(
        "/v3/shopping/hotel-offers", token=token, params=params
    )
    records = offers_payload.get("data") if offers_payload else None
    if not isinstance(records, list):
        return None
    record = next(
        (
            item for item in records
            if isinstance(item, dict)
            and str((item.get("hotel") or {}).get("hotelId") or "") == hotel_code
            and item.get("available") is not False
        ),
        None,
    )
    offers = record.get("offers") if record else None
    if not isinstance(offers, list) or not offers:
        return None
    price_record = offers[0].get("price") if isinstance(offers[0], dict) else None
    if not isinstance(price_record, dict):
        return None
    try:
        amount = float(price_record["total"])
    except (KeyError, TypeError, ValueError):
        return None
    offer_currency = str(price_record.get("currency") or "").upper()
    if amount < 0 or len(offer_currency) != 3:
        return None
    offer_url = (
        offers_payload.get("meta", {}).get("links", {}).get("self")
        if isinstance(offers_payload.get("meta"), dict)
        else None
    )
    if not offer_url:
        offer_url = f"{_base_url()}/v3/shopping/hotel-offers?{urlencode(params)}"
    return {
        "name": str((record.get("hotel") or {}).get("name") or hotel_name),
        "amount": round(amount, 2),
        "currency": offer_currency,
        "source_name": "Amadeus Hotel Search (offre disponible aux dates demandées)",
        "source_url": offer_url,
        "retrieved_at": datetime.now(UTC).isoformat(),
        "reliability": "official",
        "provider": "amadeus_hotel_search",
        "unit": "stay_total",
        "hotel_id": hotel_code,
        "adults": int(adults),
        "check_in_date": check_in_date,
        "check_out_date": check_out_date,
    }
