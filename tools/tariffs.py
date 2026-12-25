"""Connecteurs tarifaires officiels et traçabilité des prix.

Deux connecteurs sont fournis, sans jamais inventer de tarif :

1. **Flux tarifaires officiels** configurés via ``OFFICIAL_TARIFF_FEEDS``
   (URLs HTTP(S) ou fichiers locaux JSON/CSV). Chaque entrée doit fournir un
   prix et l'URL de sa source officielle ; elle est mise en cache.
2. **Sites officiels** : pour un lieu dont le prix est absent, lecture des
   offres structurées JSON-LD (schema.org ``Offer``) ou balises meta
   ``product:price:amount`` de son site ``website``.

Les devises ne sont jamais converties faute de taux de change fourni par une
source officielle : un tarif dans une autre devise est ignoré.
"""

from __future__ import annotations

import csv
import ipaddress
import json
import re
import socket
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urljoin, urlparse

import httpx
from loguru import logger
from pydantic import BaseModel

from backend.core.config import get_settings
from tools.amadeus import lookup_hotel_offer
from tools.budget import normalize_currency, parse_price
from tools.exchange_rates import convert_to_mad
from tools.normalization import normalize_name_key

Reliability = Literal[
    "official",
    "official_website",
    "estimated",
    "open_data",
    "declared",
    "unverified",
    "free_mode",
]

_ALLOWED_UNITS = {"per_trip": 1.0, "per_km": None, "per_person": 1.0}
_FREE_VALUES = {"gratuit", "gratuite", "free"}
_ALLOWED_PORTS = {None, 80, 443}
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_MAX_URL_LENGTH = 2048
_MAX_REDIRECTS = 3
_MAX_RESPONSE_BYTES = 1_000_000
_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
}
_BLOCKED_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".home.arpa",
)
_FEED_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_WEBSITE_CACHE: dict[str, tuple[float, TariffQuote | None]] = {}
_CACHE_LOCK = threading.Lock()


class TariffQuote(BaseModel):
    """Tarif sourcé et vérifiable issu d'un connecteur officiel."""

    item_name: str | None = None
    category: str | None = None
    amount: float
    currency: str
    source_name: str
    source_url: str
    retrieved_at: datetime
    reliability: Reliability = "official"
    is_official: bool = True
    provider: str = "official_feed"
    unit: str | None = None
    raw_price: str | None = None
    original_amount: float | None = None
    original_currency: str | None = None
    exchange_rate: float | None = None
    exchange_source_name: str | None = None
    exchange_source_url: str | None = None
    exchange_retrieved_at: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def reset_tariff_state() -> None:
    """Vide les caches de tarifs officiels (utile aux tests)."""
    with _CACHE_LOCK:
        _FEED_CACHE.clear()
        _WEBSITE_CACHE.clear()


def _normalize_text(value: Any) -> str:
    return normalize_name_key(str(value or ""))


def _has_price(value: Any) -> bool:
    """Indique si une valeur de prix exploitable est renseignée (0 compris)."""
    return value is not None and str(value).strip() != ""


def _is_free_value(value: Any) -> bool:
    return str(value or "").strip().lower() in _FREE_VALUES


def _explicit_price_currency(
    raw_price: Any,
    declared_currency: Any = None,
) -> str | None:
    """Retourne la devise explicitement fournie, sans en inventer une par défaut."""
    if declared_currency not in (None, ""):
        normalized = normalize_currency(str(declared_currency))
        if normalized:
            return normalized
    if isinstance(raw_price, str):
        match = re.fullmatch(
            r"\s*(\d+(?:[.,]\d+)?)\s*([A-Za-z€$£]{1,6})\s*",
            raw_price,
        )
        if match:
            return normalize_currency(match.group(2))
    return None


def _is_safe_public_url(value: Any) -> bool:
    return is_safe_public_url(value)


def _resolve_host_ips(hostname: str, port: int | None) -> list[str]:
    """Résout un nom d'hôte en adresses IP (surchargeable dans les tests)."""
    default_port = 443 if port == 443 else (port or 80)
    infos = socket.getaddrinfo(
        hostname,
        default_port,
        type=socket.SOCK_STREAM,
    )
    return sorted({str(info[4][0]) for info in infos})


def _is_public_ip(raw_ip: str) -> bool:
    try:
        address = ipaddress.ip_address(raw_ip.split("%", 1)[0])
    except ValueError:
        return False
    return bool(address.is_global) and not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def is_safe_public_url(value: Any, *, resolve_dns: bool = False) -> bool:
    """N'accepte que des URL http(s) publiques (protection SSRF).

    - schémas http/https uniquement, sans identifiants ni port exotique ;
    - rejet des noms locaux, des adresses IP non globales et des notations
      numériques ambiguës ;
    - avec ``resolve_dns=True``, toutes les adresses résolues doivent être
      publiques (bloque les domaines pointant vers le réseau interne).
    """
    if not isinstance(value, str):
        return False
    url = value.strip()
    if not url or len(url) > _MAX_URL_LENGTH:
        return False
    if any(char.isspace() or ord(char) < 32 for char in url) or "\\" in url:
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    if parsed.username or parsed.password:
        return False
    try:
        port = parsed.port
    except ValueError:
        return False
    if port not in _ALLOWED_PORTS:
        return False
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname or hostname in _BLOCKED_HOSTNAMES:
        return False
    if hostname.endswith(_BLOCKED_HOST_SUFFIXES):
        return False
    try:
        address = ipaddress.ip_address(hostname.split("%", 1)[0])
    except ValueError:
        address = None
    if address is not None:
        return _is_public_ip(hostname)
    # Noms courtiers internes et notations IPv4 non canoniques (127.1, 0x7f...).
    if "." not in hostname:
        return False
    if re.fullmatch(r"[0-9.]+", hostname) or re.fullmatch(
        r"0x[0-9a-f.]+", hostname
    ):
        return False
    if not resolve_dns:
        return True
    try:
        resolved = _resolve_host_ips(hostname, port)
    except (OSError, ValueError):
        return False
    if not resolved:
        return False
    return all(_is_public_ip(ip) for ip in resolved)


def _safe_http_get(
    url: str,
    *,
    timeout: float,
    headers: dict[str, str],
):
    """GET borné avec validation DNS et contrôle manuel des redirections.

    Les redirections ne sont jamais suivies aveuglément : chaque cible est
    revalidée (schéma, hôte, port, résolution DNS) avant tout nouvel appel.
    """
    current_url = url
    for _ in range(_MAX_REDIRECTS + 1):
        if not is_safe_public_url(current_url, resolve_dns=True):
            raise ValueError(
                "URL bloquée par la politique de sécurité (réseau non public)."
            )
        response = httpx.get(
            current_url,
            timeout=timeout,
            follow_redirects=False,
            headers=headers,
        )
        status_code = int(getattr(response, "status_code", 200) or 200)
        response_headers = getattr(response, "headers", None)
        location = None
        if response_headers is not None:
            location = response_headers.get("location") or response_headers.get(
                "Location"
            )
        if status_code in _REDIRECT_STATUSES and location:
            current_url = urljoin(current_url, str(location).strip())
            continue
        response.raise_for_status()
        if len(response.text.encode("utf-8", errors="ignore")) > _MAX_RESPONSE_BYTES:
            raise ValueError("Réponse distante trop volumineuse.")
        return response, current_url
    raise ValueError("Trop de redirections HTTP.")


def _split_feeds(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"[\n,]+", str(raw))
    return [part.strip() for part in parts if part.strip()]


def _parse_entry(
    entry: dict[str, Any],
    *,
    fallback_source_name: str = "Flux tarifaire officiel",
) -> dict[str, Any] | None:
    if not isinstance(entry, dict):
        return None
    normalized = {str(key).strip().lower(): value for key, value in entry.items()}
    name = str(normalized.get("name") or normalized.get("item") or "").strip()
    raw_price = normalized.get("price")
    if raw_price is None:
        raw_price = normalized.get("amount")
    if raw_price is None or str(raw_price).strip() == "" or not name:
        return None
    source_url = str(
        normalized.get("source_url")
        or normalized.get("url")
        or normalized.get("official_url")
        or ""
    ).strip()
    if not is_safe_public_url(source_url):
        return None
    validity = normalized.get("valid_until")
    if validity:
        try:
            valid_until = datetime.fromisoformat(str(validity))
            if valid_until.tzinfo is None:
                valid_until = valid_until.replace(tzinfo=UTC)
            if valid_until < datetime.now(UTC):
                return None
        except ValueError:
            pass
    declared_currency = (
        normalized.get("currency")
        or normalized.get("price_currency")
        or None
    )
    if (
        declared_currency not in (None, "")
        and normalize_currency(str(declared_currency)) is None
    ):
        return None
    currency = _explicit_price_currency(raw_price, declared_currency)
    if currency is None and not _is_free_value(raw_price):
        return None
    mode = str(normalized.get("mode") or normalized.get("travel_mode") or "").strip()
    if mode:
        aliases = {
            "walking": "foot",
            "walk": "foot",
            "à pied": "foot",
            "a pied": "foot",
            "pied": "foot",
            "bike": "bike",
            "bicycle": "bike",
            "cycling": "bike",
            "vélo": "bike",
            "velo": "bike",
            "car": "car",
            "driving": "car",
            "voiture": "car",
            "taxi": "car",
            "bus": "bus",
            "train": "train",
        }
        mode = aliases.get(mode.lower(), mode.lower())
    return {
        "name": name,
        "name_key": _normalize_text(name),
        "raw_price": str(raw_price).strip(),
        "currency": currency,
        "category": str(normalized.get("category") or "").strip() or None,
        "destination": str(normalized.get("destination") or "").strip() or None,
        "destination_key": _normalize_text(normalized.get("destination")),
        "source_name": str(
            normalized.get("source_name") or fallback_source_name
        ).strip(),
        "source_url": source_url,
        "retrieved_at": str(normalized.get("retrieved_at") or "").strip() or None,
        "valid_from": str(normalized.get("valid_from") or "").strip() or None,
        "valid_until": str(normalized.get("valid_until") or "").strip() or None,
        "reliability": str(normalized.get("reliability") or "official"),
        "mode": mode or None,
        "unit": str(normalized.get("unit") or "").strip().lower() or None,
        "notes": str(normalized.get("notes") or "").strip() or None,
    }


def _load_feed_payload(
    location: str,
    timeout: float,
    *,
    api_key: str = "",
) -> Any:
    if urlparse(location).scheme.lower() in {"http", "https"}:
        settings = get_settings()
        response, _ = _safe_http_get(
            location,
            timeout=timeout,
            headers={
                "User-Agent": settings.nominatim_user_agent,
                "Accept": "application/json, text/csv;q=0.9, */*;q=0.5",
                **({"Authorization": f"Bearer {api_key}"} if api_key else {}),
            },
        )
        text = response.text
    else:
        path = Path(location).expanduser()
        if not path.is_file():
            return None
        text = path.read_text(encoding="utf-8-sig")
    stripped = text.lstrip()
    if not stripped:
        return None
    if stripped[0] in "[{":
        return json.loads(stripped)
    return list(csv.DictReader(stripped.splitlines()))


def _extract_raw_entries(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("tariffs", "items", "entries", "data", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        return [payload]
    return []


def _get_feed_entries(
    *,
    destination: str | None = None,
    currency: str | None = None,
    check_in_date: str | None = None,
    check_out_date: str | None = None,
    adults: int = 1,
) -> list[dict[str, Any]]:
    settings = get_settings()
    if not settings.official_tariffs_enabled:
        return []
    raw_feeds = _split_feeds(settings.official_tariff_feeds)
    values = {
        "destination": quote(str(destination or ""), safe=""),
        "currency": quote(str(currency or ""), safe=""),
        "check_in": quote(str(check_in_date or ""), safe=""),
        "check_out": quote(str(check_out_date or ""), safe=""),
        "adults": quote(str(max(1, min(9, int(adults)))), safe=""),
    }
    feeds = []
    for raw_feed in raw_feeds:
        try:
            feeds.append(raw_feed.format_map(values))
        except (KeyError, ValueError):
            logger.warning("Flux tarifaire ignoré : placeholder inconnu dans '{}'.", raw_feed)

    if not feeds:
        return []
    cache_key = "|".join(feeds)
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _FEED_CACHE.get(cache_key)
        if cached and cached[0] > now:
            return cached[1]

    entries: list[dict[str, Any]] = []
    for location in feeds:
        try:
            payload = _load_feed_payload(
                location,
                settings.official_tariff_timeout_seconds,
                api_key=settings.official_tariff_api_key,
            )
        except Exception as exc:  # noqa: BLE001 - un flux en panne ne bloque pas
            logger.warning("Flux tarifaire officiel indisponible '{}': {}", location, exc)
            continue
        for raw_entry in _extract_raw_entries(payload):
            parsed = _parse_entry(raw_entry)
            if parsed is not None:
                entries.append(parsed)

    with _CACHE_LOCK:
        _FEED_CACHE[cache_key] = (
            time.monotonic() + settings.official_tariff_cache_ttl_seconds,
            entries,
        )
    return entries


def _quote_from_entry(
    entry: dict[str, Any],
    *,
    currency: str | None,
    item_name: str | None = None,
) -> TariffQuote | None:
    target_currency = normalize_currency(currency)
    if target_currency is None:
        return None
    amount, quote_currency, convertible = parse_price(
        entry["raw_price"],
        item_currency=entry.get("currency"),
        target_currency=target_currency,
    )
    original_amount = amount
    original_currency = quote_currency
    exchange: dict[str, Any] | None = None
    if amount is not None and not convertible and target_currency == "MAD" and quote_currency:
        exchange = convert_to_mad(amount, quote_currency)
        if exchange is not None:
            amount = float(exchange["amount"])
            quote_currency = "MAD"
            convertible = True
    if amount is None or not convertible or amount < 0:
        return None
    final_currency = quote_currency or target_currency
    if final_currency != target_currency:
        return None
    retrieved_at = datetime.now(UTC)
    if entry.get("retrieved_at"):
        try:
            parsed_at = datetime.fromisoformat(str(entry["retrieved_at"]))
            retrieved_at = (
                parsed_at.replace(tzinfo=UTC)
                if parsed_at.tzinfo is None
                else parsed_at
            )
        except ValueError:
            pass
    reliability = entry.get("reliability") or "official"
    if reliability not in {
        "official",
        "official_website",
        "estimated",
        "open_data",
        "declared",
        "unverified",
    }:
        return None
    return TariffQuote(
        item_name=item_name or entry["name"],
        category=entry.get("category"),
        amount=round(float(amount), 2),
        currency=final_currency,
        source_name=entry["source_name"],
        source_url=entry["source_url"],
        retrieved_at=retrieved_at,
        reliability=reliability,
        is_official=reliability in {"official", "official_website"},
        provider="official_feed",
        unit=entry.get("unit"),
        raw_price=entry.get("raw_price"),
        original_amount=original_amount if exchange else None,
        original_currency=original_currency if exchange else None,
        exchange_rate=float(exchange["rate"]) if exchange else None,
        exchange_source_name=str(exchange["source_name"]) if exchange else None,
        exchange_source_url=exchange.get("source_url") if exchange else None,
        exchange_retrieved_at=(
            datetime.fromisoformat(str(exchange["retrieved_at"])) if exchange else None
        ),
    )


def lookup_official_tariff(
    name: str,
    *,
    destination: str | None = None,
    category: str | None = None,
    currency: str | None = None,
    check_in_date: str | None = None,
    check_out_date: str | None = None,
    adults: int = 1,
) -> TariffQuote | None:
    """Cherche un tarif dans les flux officiels configurés (sans invention)."""
    target_currency = normalize_currency(currency)
    if target_currency is None:
        return None
    name_key = _normalize_text(name)
    destination_key = _normalize_text(destination)
    category_key = _normalize_text(category)
    if not name_key:
        return None
    for entry in _get_feed_entries(
        destination=destination,
        currency=target_currency,
        check_in_date=check_in_date,
        check_out_date=check_out_date,
        adults=adults,
    ):
        if entry.get("category") and str(entry["category"]).lower() == "transport":
            continue
        entry_name = entry["name_key"]
        if not entry_name:
            continue
        if not (
            entry_name == name_key
            or (len(entry_name) >= 4 and entry_name in name_key)
            or (len(name_key) >= 4 and name_key in entry_name)
        ):
            continue
        if entry.get("destination_key") and destination_key and (
            entry["destination_key"] not in destination_key
            and destination_key not in entry["destination_key"]
        ):
            continue
        if entry.get("destination_key") and not destination_key:
            continue
        valid_from = entry.get("valid_from")
        valid_until = entry.get("valid_until")
        if check_in_date and valid_until and check_in_date > valid_until:
            continue
        if check_out_date and valid_from and check_out_date < valid_from:
            continue
        if category_key and entry.get("category"):
            entry_category = _normalize_text(entry["category"])
            if (
                entry_category
                and entry_category != category_key
                and entry_category not in category_key
                and category_key not in entry_category
            ):
                # Accepter les catégories proches (museum/attraction...)
                continue
        quote = _quote_from_entry(entry, currency=target_currency, item_name=name)
        if quote is not None and quote.reliability in {
            "official", "official_website", "estimated"
        }:
            return quote
    return None


def _jsonld_price_candidates(payload: Any) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for item in payload:
            candidates.extend(_jsonld_price_candidates(item))
        return candidates
    if not isinstance(payload, dict):
        return candidates
    price = payload.get("price")
    if price is None:
        price = payload.get("lowPrice")
    if price is not None and not isinstance(price, (dict, list)):
        candidates.append(
            {
                "name": payload.get("name"),
                "price": price,
                "currency": payload.get("priceCurrency"),
            }
        )
    for key in ("offers", "makesOffer", "hasOfferCatalog", "itemListElement", "mainEntity"):
        if key in payload:
            candidates.extend(_jsonld_price_candidates(payload[key]))
    return candidates


_META_PRICE_RE = re.compile(
    r"<meta\b[^>]*?(?:property|name|itemprop)=[\"']"
    r"(?:product:price:amount|og:price:amount|price)[\"'][^>]*?>",
    re.IGNORECASE | re.DOTALL,
)
_META_CONTENT_RE = re.compile(r"content=[\"']([^\"']+)[\"']", re.IGNORECASE)
_META_CURRENCY_RE = re.compile(
    r"<meta\b[^>]*?(?:property|name|itemprop)=[\"']"
    r"(?:product:price:currency|og:price:currency|priceCurrency)[\"'][^>]*?>",
    re.IGNORECASE | re.DOTALL,
)
_SCRIPT_JSONLD_RE = re.compile(
    r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)


def _parse_website_offers(
    text: str,
    *,
    currency: str | None,
) -> tuple[float, str] | None:
    target_currency = normalize_currency(currency)
    if target_currency is None:
        return None
    candidates: list[dict[str, Any]] = []
    for block in _SCRIPT_JSONLD_RE.findall(text or ""):
        try:
            payload = json.loads(block.strip())
        except (json.JSONDecodeError, TypeError):
            continue
        candidates.extend(_jsonld_price_candidates(payload))

    meta_currency_match = _META_CURRENCY_RE.search(text or "")
    meta_currency = None
    if meta_currency_match:
        content = _META_CONTENT_RE.search(meta_currency_match.group(0))
        if content:
            meta_currency = content.group(1).strip()
    for tag in _META_PRICE_RE.findall(text or ""):
        content = _META_CONTENT_RE.search(tag)
        if content:
            candidates.append(
                {"price": content.group(1).strip(), "currency": meta_currency}
            )

    for candidate in candidates:
        raw_price = candidate.get("price")
        if raw_price is None:
            continue
        item_currency = candidate.get("currency")
        explicit_currency = _explicit_price_currency(raw_price, item_currency)
        if explicit_currency is None and not _is_free_value(raw_price):
            continue
        amount, detected_currency, convertible = parse_price(
            raw_price,
            item_currency=str(explicit_currency) if explicit_currency else None,
            target_currency=target_currency,
        )
        if amount is None or not convertible or amount < 0:
            continue
        final_currency = detected_currency or target_currency
        if final_currency != target_currency:
            continue
        return round(float(amount), 2), final_currency
    return None


def find_website_offer(
    place: dict[str, Any],
    *,
    currency: str | None,
) -> TariffQuote | None:
    """Lit une offre tarifaire structurée sur le site officiel d'un lieu."""
    target_currency = normalize_currency(currency)
    if target_currency is None:
        return None
    settings = get_settings()
    if not settings.official_tariffs_enabled:
        return None
    website = place.get("website")
    if not is_safe_public_url(website):
        return None
    url = str(website).strip()
    now = time.monotonic()
    cache_key = f"{url}|{target_currency}"
    with _CACHE_LOCK:
        cached = _WEBSITE_CACHE.get(cache_key)
        if cached and cached[0] > now:
            return cached[1]

    quote: TariffQuote | None = None
    try:
        response, final_url = _safe_http_get(
            url,
            timeout=settings.official_tariff_timeout_seconds,
            headers={
                "User-Agent": settings.nominatim_user_agent,
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        parsed = _parse_website_offers(response.text, currency=target_currency)
        if parsed is not None:
            amount, detected_currency = parsed
            if not is_safe_public_url(final_url):
                final_url = url
            hostname = urlparse(final_url).hostname or urlparse(url).hostname or ""
            quote = TariffQuote(
                item_name=str(place.get("name") or "") or None,
                category=str(place.get("category") or "") or None,
                amount=amount,
                currency=detected_currency,
                source_name=hostname or "Site officiel",
                source_url=final_url,
                retrieved_at=datetime.now(UTC),
                reliability="official_website",
                is_official=True,
                provider="official_website",
                raw_price=str(amount),
            )
    except Exception as exc:  # noqa: BLE001 - un site en panne ne bloque pas
        logger.warning("Lecture du tarif officiel impossible '{}': {}", url, exc)

    with _CACHE_LOCK:
        _WEBSITE_CACHE[cache_key] = (
            time.monotonic() + settings.official_tariff_cache_ttl_seconds,
            quote,
        )
    return quote


def annotate_price_provenance(
    place: dict[str, Any],
    *,
    reliability: str | None = None,
) -> dict[str, Any]:
    """Complète les champs de traçabilité d'un prix déjà déclaré par la source."""
    if not isinstance(place, dict):
        return {}
    enriched = dict(place)
    if not _has_price(enriched.get("price")):
        return enriched
    source_url = enriched.get("price_source_url") or enriched.get("source_url")
    source_name = (
        enriched.get("price_source_name")
        or enriched.get("source_name")
        or enriched.get("source")
    )
    if not enriched.get("price_source_url") and source_url:
        enriched["price_source_url"] = source_url
    if not enriched.get("price_source_name") and source_name:
        enriched["price_source_name"] = source_name
    if not enriched.get("price_retrieved_at") and enriched.get("retrieved_at"):
        enriched["price_retrieved_at"] = enriched["retrieved_at"]
    if not enriched.get("price_source"):
        enriched["price_source"] = "source_declared"
    if not enriched.get("price_reliability"):
        if reliability:
            enriched["price_reliability"] = reliability
        elif not source_url:
            enriched["price_reliability"] = "unverified"
        elif "openstreetmap.org" in str(source_url):
            enriched["price_reliability"] = "open_data"
        else:
            enriched["price_reliability"] = "declared"
    return enriched


def _apply_quote(place: dict[str, Any], quote: TariffQuote) -> dict[str, Any]:
    enriched = dict(place)
    amount_text = f"{quote.amount:g} {quote.currency}"
    enriched.update(
        {
            "price": amount_text,
            "price_currency": quote.currency,
            "price_source": quote.provider,
            "price_source_name": quote.source_name,
            "price_source_url": quote.source_url,
            "price_retrieved_at": quote.retrieved_at.isoformat(),
            "price_reliability": quote.reliability,
            "price_original_amount": quote.original_amount,
            "price_original_currency": quote.original_currency,
            "exchange_rate": quote.exchange_rate,
            "exchange_source_name": quote.exchange_source_name,
            "exchange_source_url": quote.exchange_source_url,
            "exchange_retrieved_at": (
                quote.exchange_retrieved_at.isoformat()
                if quote.exchange_retrieved_at else None
            ),
        }
    )
    return enriched


def enrich_place_with_official_tariff(
    place: dict[str, Any],
    *,
    destination: str,
    currency: str,
    allow_website: bool = True,
    check_in_date: str | None = None,
    check_out_date: str | None = None,
    adults: int = 1,
) -> dict[str, Any]:
    """Ajoute un tarif officiel traçable à un lieu, prioritairement au flux."""
    if not isinstance(place, dict):
        return {}
    enriched = annotate_price_provenance(place)
    name = str(enriched.get("name") or "").strip()
    if not name:
        return enriched

    existing_official = (
        _has_price(enriched.get("price"))
        and enriched.get("price_reliability") in {"official", "official_website"}
    )
    feed_quote = lookup_official_tariff(
        name,
        destination=destination,
        category=enriched.get("category"),
        currency=currency,
        check_in_date=check_in_date,
        check_out_date=check_out_date,
        adults=adults,
    )
    if (
        feed_quote is not None
        and not existing_official
        and (
            feed_quote.reliability == "official"
            or not _has_price(enriched.get("price"))
        )
    ):
        return _apply_quote(enriched, feed_quote)

    place_category = _normalize_text(enriched.get("category"))
    is_accommodation = any(
        token in place_category
        for token in ("hotel", "accommodation", "guest house", "hostel", "riad", "lodging")
    )
    if is_accommodation and check_in_date and check_out_date:
        live_offer = lookup_hotel_offer(
            name,
            destination=destination,
            check_in_date=check_in_date,
            check_out_date=check_out_date,
            adults=adults,
            currency=currency,
            hotel_id=enriched.get("amadeus_hotel_id"),
        )
        if live_offer is not None and not existing_official:
            try:
                quote = TariffQuote(
                    item_name=str(live_offer["name"]),
                    category="accommodation",
                    amount=float(live_offer["amount"]),
                    currency=str(live_offer["currency"]),
                    source_name=str(live_offer["source_name"]),
                    source_url=str(live_offer["source_url"]),
                    retrieved_at=datetime.fromisoformat(str(live_offer["retrieved_at"])),
                    reliability="official",
                    is_official=True,
                    provider="amadeus_hotel_search",
                    unit="stay_total",
                    raw_price=f'{live_offer["amount"]} {live_offer["currency"]}',
                )
            except (KeyError, TypeError, ValueError):
                quote = None
            if quote is not None:
                enriched = _apply_quote(enriched, quote)
                enriched["price_quote_context"] = {
                    "adults": int(live_offer["adults"]),
                    "check_in_date": live_offer["check_in_date"],
                    "check_out_date": live_offer["check_out_date"],
                    "unit": "total du séjour, une chambre",
                }
                return enriched

    if _has_price(enriched.get("price")):
        return enriched
    date_dependent_accommodation = bool(
        check_in_date
        and check_out_date
        and any(token in place_category for token in ("hotel", "accommodation", "guest house", "hostel", "riad", "lodging"))
    )
    if date_dependent_accommodation:
        # Une offre statique JSON-LD « à partir de » n'est pas un tarif de
        # chambre disponible pour les dates demandées.
        allow_website = False
    if not allow_website:
        return enriched
    website_quote = find_website_offer(enriched, currency=currency)
    if website_quote is not None:
        return _apply_quote(enriched, website_quote)
    return enriched


def enrich_program_with_official_tariffs(
    program: dict[str, Any],
    *,
    destination: str,
    currency: str,
    check_in_date: str | None = None,
    check_out_date: str | None = None,
    adults: int = 1,
) -> dict[str, Any]:
    """Parcourt les lieux d'un programme et complète les prix officiels manquants."""
    if not isinstance(program, dict):
        return {}
    settings = get_settings()
    if not settings.official_tariffs_enabled:
        return program
    max_website_lookups = max(0, int(settings.official_tariff_max_lookups or 0))
    website_lookups = 0
    enriched_program = dict(program)
    items: list[dict[str, Any]] = []
    for day in program.get("items") or []:
        if not isinstance(day, dict):
            continue
        day_copy = dict(day)
        for key in ("places", "restaurant", "accommodation", "activity"):
            value = day_copy.get(key)
            if key == "places" and isinstance(value, list):
                new_places = []
                for place in value:
                    if not isinstance(place, dict):
                        new_places.append(place)
                        continue
                    needs_website = bool(
                        not _has_price(place.get("price")) and place.get("website")
                    )
                    allow_website = website_lookups < max_website_lookups
                    enriched_place = enrich_place_with_official_tariff(
                        place,
                        destination=destination,
                        currency=currency,
                        allow_website=allow_website,
                        check_in_date=check_in_date,
                        check_out_date=check_out_date,
                        adults=adults,
                    )
                    if needs_website and allow_website:
                        website_lookups += 1
                    new_places.append(enriched_place)
                day_copy["places"] = new_places
            elif isinstance(value, dict):
                needs_website = bool(
                    not _has_price(value.get("price")) and value.get("website")
                )
                allow_website = website_lookups < max_website_lookups
                enriched_item = enrich_place_with_official_tariff(
                    value,
                    destination=destination,
                    currency=currency,
                    allow_website=allow_website,
                    check_in_date=check_in_date,
                    check_out_date=check_out_date,
                    adults=adults,
                )
                if needs_website and allow_website:
                    website_lookups += 1
                day_copy[key] = enriched_item
        items.append(day_copy)
    enriched_program["items"] = items
    return enriched_program


def resolve_transport_cost(
    leg: dict[str, Any],
    *,
    destination: str,
    currency: str,
    check_in_date: str | None = None,
    check_out_date: str | None = None,
    adults: int = 1,
) -> dict[str, Any] | None:
    """Retourne un coût de transport officiel/documenté pour un trajet.

    - marche à pied : coût nul explicite (mode sans frais) ;
    - autres modes : uniquement si un tarif officiel configuré correspond au
      mode et à la destination (``per_trip``, ``per_km`` ou ``per_person``).
      Sinon ``None`` : aucun coût n'est inventé.
    """
    mode = str(leg.get("mode") or "").strip().lower()
    if not mode:
        # Un mode manquant n'est pas une marche : aucun coût gratuit ne peut
        # être déclaré sans preuve explicite du mode piéton.
        return None
    target_currency = normalize_currency(currency)
    if target_currency is None:
        return None
    if mode == "foot":
        return {
            "amount": 0.0,
            "currency": target_currency,
            "price_source": "free_mode",
            "price_source_name": "Déplacement à pied",
            "price_source_url": None,
            "price_reliability": "free_mode",
            "note": "Mode piéton sans frais de transport.",
        }

    destination_key = _normalize_text(destination)
    for entry in _get_feed_entries(
        destination=destination,
        currency=target_currency,
        check_in_date=check_in_date,
        check_out_date=check_out_date,
        adults=adults,
    ):
        entry_category = _normalize_text(entry.get("category"))
        if entry_category and "transport" not in entry_category:
            continue
        if not entry_category and not entry.get("mode"):
            continue
        entry_mode = entry.get("mode")
        if entry_mode and entry_mode != mode:
            continue
        if entry.get("destination_key") and destination_key and (
            entry["destination_key"] not in destination_key
            and destination_key not in entry["destination_key"]
        ):
            continue
        if entry.get("destination_key") and not destination_key:
            continue
        unit = entry.get("unit") or "per_trip"
        if unit not in _ALLOWED_UNITS:
            continue
        quote = _quote_from_entry(entry, currency=target_currency)
        if quote is None or quote.reliability not in {
            "official", "official_website", "estimated"
        }:
            continue
        amount = quote.amount
        if unit == "per_km":
            distance_km = leg.get("distance_km")
            if distance_km is None:
                continue
            amount = amount * float(distance_km)
        elif unit == "per_person":
            try:
                traveler_count = max(1, int(adults or 1))
            except (TypeError, ValueError):
                traveler_count = 1
            amount = amount * traveler_count
        if amount < 0:
            continue
        return {
            "amount": round(float(amount), 2),
            "currency": quote.currency,
            "price_source": "official_tariff",
            "price_source_name": quote.source_name,
            "price_source_url": quote.source_url,
            "price_reliability": quote.reliability,
            "price_retrieved_at": quote.retrieved_at.isoformat(),
            "note": (
                f"Tarif estimé sourcé ({unit})."
                if quote.reliability == "estimated"
                else f"Tarif officiel ({unit})."
            ),
        }
    return None
