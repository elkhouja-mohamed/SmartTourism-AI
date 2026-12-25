"""Recherche Web Tavily et enrichissement tarifaire prudent des résultats OSM.

Tavily fournit des pages et extraits de recherche, pas une garantie tarifaire.
Un prix n'est attaché à un lieu que si le nom OSM est présent dans la source
et si un montant avec devise et contexte tarifaire explicite est trouvé.
Tous les prix Tavily restent non confirmés; deux domaines concordants sont
marqués ``cross_checked`` mais demeurent des estimations dans le budget.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import threading
import time
import unicodedata
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from loguru import logger
from sqlalchemy.exc import SQLAlchemyError

from backend.core.config import get_settings
from backend.database.search_cache import (
    load_tavily_search_cache,
    save_tavily_search_cache,
)
from tools.normalization import normalize_name_key
from tools.tariffs import is_safe_public_url

_SEARCH_URL = "https://api.tavily.com/search"
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_LIMIT = 256

_CURRENCY_TOKEN = r"(?:US\$|C\$|DIRHAMS?|MAD|DHS?|EUR|USD|GBP|CHF|CAD|€|\$|£)"
_AMOUNT_TOKEN = (
    r"(?:\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d{1,2})?"
    r"|\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?"
    r"|\d{1,6}(?:[.,]\d{1,2})?)"
)
_PRICE_PATTERN = re.compile(
    rf"(?:(?<![\w.,])(?P<currency_before>{_CURRENCY_TOKEN})(?![A-Za-z])\s*"
    rf"(?P<amount_before>{_AMOUNT_TOKEN})(?![\d.,])"
    rf"|(?<![\w.,])(?P<amount_after>{_AMOUNT_TOKEN})(?![\d.,])\s*"
    rf"(?P<currency_after>{_CURRENCY_TOKEN})(?![A-Za-z]))",
    re.IGNORECASE,
)
_RANGE_CONNECTOR = r"(?:[-–—/]|to|à|a|et|and|au|aux)"
_RANGE_BEFORE = re.compile(
    rf"(?:\b(?:from|de|entre|between|da|desde)\s+)?"
    rf"\d[\d\s.,]*(?:{_CURRENCY_TOKEN})?\s*{_RANGE_CONNECTOR}\s*$",
    re.IGNORECASE,
)
_RANGE_AFTER = re.compile(
    rf"^\s*{_RANGE_CONNECTOR}\s*(?:{_CURRENCY_TOKEN}\s*)?\d",
    re.IGNORECASE,
)

_CURRENCY_CODES = {
    "mad": "MAD",
    "dh": "MAD",
    "dhs": "MAD",
    "dirham": "MAD",
    "dirhams": "MAD",
    "eur": "EUR",
    "€": "EUR",
    "usd": "USD",
    "us$": "USD",
    "$": "USD",
    "gbp": "GBP",
    "£": "GBP",
    "chf": "CHF",
    "cad": "CAD",
    "c$": "CAD",
}

_PRICE_CONTEXTS = {
    "restaurants": re.compile(
        r"\b(menus?|meals?|dish(?:es)?|repas|plats?|cartes?|formules?|prix|prices?"
        r"|average|moyen|par personne|per person|pour deux|for two)\b",
        re.IGNORECASE,
    ),
    "accommodations": re.compile(
        r"\b(per night|a night|nightly|room rates?|per room|par nuit|nuitées?|nuits?"
        r"|chambres?|rooms?)\b|/\s*night",
        re.IGNORECASE,
    ),
    "tourism": re.compile(
        r"\b(tickets?|admissions?|entrances?|entry fees?|billets?|entrées?|tarifs?"
        r"|plein tarif|tarif réduit|prix d'entrée|prix)\b",
        re.IGNORECASE,
    ),
    "activities": re.compile(
        r"\b(tickets?|admissions?|entrances?|bookings?|reservations?|réservations?"
        r"|billets?|entrées?|tarifs?|prix|par personne|per person|sessions?|heures?|hours?)\b",
        re.IGNORECASE,
    ),
    "transport": re.compile(
        r"\b(fares?|tickets?|one way|single ride|taxis?|bus|trains?|tram|metro"
        r"|billets?|trajets?|tarifs?|courses?|prix|prices?|par personne|per person)\b",
        re.IGNORECASE,
    ),
}

_UNIT_PATTERNS = {
    "per_person": re.compile(
        r"\b(per person|per visitor|per adult|par personne|par visiteur|par adulte)\b",
        re.IGNORECASE,
    ),
    "per_night": re.compile(
        r"\b(per night|a night|nightly|room rates?|par nuit|la nuit|nuitées?)\b|/\s*night",
        re.IGNORECASE,
    ),
    "per_trip": re.compile(
        r"\b(per ride|per trip|per taxi|one way|single ride|flat fares?"
        r"|par course|par trajet|aller simple)\b",
        re.IGNORECASE,
    ),
}


def reset_tavily_cache() -> None:
    """Vide le cache de recherche (utile aux tests et à l'administration)."""
    with _CACHE_LOCK:
        _CACHE.clear()


def _load_persistent_cache(cache_key: str, ttl: int) -> dict[str, Any] | None:
    try:
        return load_tavily_search_cache(cache_key, max_age_seconds=ttl)
    except SQLAlchemyError as exc:
        logger.warning(
            "Cache PostgreSQL Tavily indisponible en lecture: {}",
            type(exc).__name__,
        )
        return None


def _save_persistent_cache(
    cache_key: str,
    payload: dict[str, Any],
    ttl: int,
) -> None:
    try:
        cache_payload = {
            key: value for key, value in payload.items() if key != "query"
        }
        save_tavily_search_cache(
            cache_key,
            cache_payload,
            max_age_seconds=ttl,
        )
    except SQLAlchemyError as exc:
        logger.warning(
            "Cache PostgreSQL Tavily indisponible en écriture: {}",
            type(exc).__name__,
        )


def _remember_result(cache_key: str, payload: dict[str, Any], ttl: int) -> None:
    with _CACHE_LOCK:
        if cache_key not in _CACHE and len(_CACHE) >= _CACHE_LIMIT:
            oldest = min(_CACHE, key=lambda key: _CACHE[key][0])
            _CACHE.pop(oldest, None)
        _CACHE[cache_key] = (
            time.monotonic() + ttl,
            json.loads(json.dumps(payload, ensure_ascii=False)),
        )


def _canonical_url(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return ""
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return ""
    if not is_safe_public_url(value, resolve_dns=False):
        return ""
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), "", ""))


def _deduplicate_results(results: Any) -> list[dict[str, Any]]:
    """Déduplique les pages par URL canonique, puis par titre normalisé."""
    unique: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    if not isinstance(results, list):
        return unique
    for raw in results:
        if not isinstance(raw, dict):
            continue
        raw_url = str(raw.get("url") or "").strip()
        canonical_url = _canonical_url(raw_url)
        url = raw_url if canonical_url else ""
        title_key = normalize_name_key(str(raw.get("title") or ""))
        if (canonical_url and canonical_url in seen_urls) or (
            not canonical_url and title_key and title_key in seen_titles
        ):
            continue
        item = {
            "title": str(raw.get("title") or "Source Web").strip(),
            "url": url,
            "content": "\n".join(
                part.strip()
                for part in (raw.get("content"), raw.get("raw_content"))
                if isinstance(part, str) and part.strip()
            )[:12_000],
            "score": raw.get("score"),
            "published_date": raw.get("published_date"),
        }
        if canonical_url:
            seen_urls.add(canonical_url)
        if title_key:
            seen_titles.add(title_key)
        if item["url"] and (item["content"] or item["title"]):
            unique.append(item)
    return unique


def search_web(query: str, *, max_results: int | None = None) -> dict[str, Any]:
    """Consulte PostgreSQL puis les caches mémoire avant d'appeler Tavily."""
    settings = get_settings()
    cleaned = re.sub(r"\s+", " ", str(query or "")).strip()
    if not cleaned:
        return {"status": "error", "results": [], "errors": ["Requête Tavily vide."]}

    result_limit = max(
        1,
        min(int(max_results or getattr(settings, "tavily_max_results", 8)), 20),
    )
    search_depth = getattr(settings, "tavily_search_depth", "basic")
    cache_key = hashlib.sha256(
        json.dumps(
            [cleaned, result_limit, search_depth],
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    ttl = max(0, int(getattr(settings, "tavily_cache_ttl_seconds", 0)))

    if ttl:
        cached = _load_persistent_cache(cache_key, ttl)
        if cached is not None:
            cached["query"] = cleaned
            return json.loads(json.dumps(cached, ensure_ascii=False))

    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached and cached[0] > now:
            return json.loads(json.dumps(cached[1], ensure_ascii=False))
        if cached:
            _CACHE.pop(cache_key, None)

    if not settings.tavily_enabled or not settings.tavily_api_key.strip():
        return {
            "status": "disabled",
            "query": cleaned,
            "results": [],
            "errors": ["Tavily désactivé ou clé TAVILY_API_KEY absente."],
        }

    try:
        response = httpx.post(
            _SEARCH_URL,
            headers={
                "Authorization": f"Bearer {settings.tavily_api_key.strip()}",
                "Content-Type": "application/json",
            },
            json={
                "query": cleaned,
                "topic": "general",
                "search_depth": search_depth,
                "max_results": result_limit,
                "chunks_per_source": 3,
                "include_answer": False,
                "include_raw_content": "markdown",
                "max_age_hours": 24,
            },
            timeout=settings.tavily_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Réponse Tavily JSON invalide.")
        result = {
            "status": "ok",
            "query": cleaned,
            "retrieved_at": datetime.now(UTC).isoformat(),
            "results": _deduplicate_results(payload.get("results")),
            "errors": [],
        }
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.warning("Recherche Tavily indisponible : {}", exc)
        return {
            "status": "error",
            "query": cleaned,
            "retrieved_at": datetime.now(UTC).isoformat(),
            "results": [],
            "errors": ["Recherche Web Tavily temporairement indisponible."],
        }

    if ttl:
        # Le cache conserve une copie isolée : les enrichissements ajoutés
        # par les appelants ne doivent pas contaminer les réponses suivantes.
        cached_copy = json.loads(json.dumps(result, ensure_ascii=False))
        _remember_result(cache_key, cached_copy, ttl)
        _save_persistent_cache(cache_key, cached_copy, ttl)
    return result


def build_tourism_price_query(
    category: str,
    destination: str,
    *,
    place_names: list[str] | None = None,
    preferences: str | None = None,
    currency: str | None = None,
    check_in_date: str | None = None,
    check_out_date: str | None = None,
    adults: int | None = None,
) -> str:
    """Crée une recherche tarifaire adaptée à la catégorie et aux préférences."""
    category_prompts = {
        "restaurants": "menu, repas et prix par personne",
        "accommodations": "prix d'une chambre par nuit et dates",
        "tourism": "tarif d'entrée et prix des billets",
        "activities": "prix et tarif par personne",
        "transport": "tarifs de transport et prix de billet/course",
    }
    focus = category_prompts.get(category, "prix et tarifs publiés")
    names = [str(name).strip() for name in (place_names or []) if str(name).strip()]
    query = f"{focus} à {destination}"
    if names:
        query += "; lieux exacts : " + ", ".join(f'"{name}"' for name in names[:8])
    if currency:
        query += f"; devise souhaitée {currency}"
    if check_in_date or check_out_date:
        query += f"; séjour du {check_in_date or '?'} au {check_out_date or '?'}"
    if adults:
        query += f"; {max(1, int(adults))} adulte(s)"
    if preferences and preferences.strip():
        query += f"; préférences utilisateur : {preferences.strip()[:500]}"
    query += (
        "; privilégier les tarifs explicitement publiés sur des sources fournisseurs ou officielles"
    )
    return query


def _parse_amount(raw_amount: str) -> float | None:
    """Convertit un montant avec séparateurs de milliers/décimales."""
    text = re.sub(r"\s+", "", str(raw_amount or ""))
    if not text:
        return None
    try:
        if "," in text and "." in text:
            decimal_sep = "," if text.rfind(",") > text.rfind(".") else "."
            thousand_sep = "." if decimal_sep == "," else ","
            normalized = text.replace(thousand_sep, "").replace(decimal_sep, ".")
        elif "," in text or "." in text:
            sep = "," if "," in text else "."
            if re.fullmatch(rf"\d{{1,3}}(?:{re.escape(sep)}\d{{3}})+", text):
                normalized = text.replace(sep, "")
            else:
                normalized = text.replace(sep, ".")
        else:
            normalized = text
        return float(normalized)
    except ValueError:
        return None


def _contains_phrase(phrase: str, text: str) -> bool:
    """Vérifie qu'une expression normalisée apparaît en mots entiers."""
    return bool(phrase) and f" {phrase} " in f" {text} "


def _detect_price_unit(text: str) -> str | None:
    """Détecte l'unité explicite d'un prix pour éviter les additions incohérentes."""
    # Une mention « par personne » prime sur l'unité par défaut du trajet.
    if _UNIT_PATTERNS["per_person"].search(text):
        return "per_person"
    if _UNIT_PATTERNS["per_night"].search(text):
        return "per_night"
    if _UNIT_PATTERNS["per_trip"].search(text):
        return "per_trip"
    return None


def _price_quantity(unit: str | None, adults: int | None) -> int:
    if unit != "per_person":
        return 1
    try:
        return max(1, min(99, int(adults or 1)))
    except (TypeError, ValueError):
        return 1


def _sentence_around(text: str, start: int, end: int) -> str:
    """Extrait la phrase/segment qui contient le montant (sans la suivante)."""
    delimiters = ("\n", ". ", "! ", "? ", "; ")
    left = 0
    for delimiter in delimiters:
        index = text.rfind(delimiter, 0, start)
        if index != -1:
            left = max(left, index + len(delimiter))
    right = len(text)
    for delimiter in delimiters:
        index = text.find(delimiter, end)
        if index != -1:
            right = min(right, index)
    return text[left:right]


def _clean_web_text(value: Any) -> str:
    text = html.unescape(str(value or ""))
    return re.sub(r"\*\*|__|`", " ", text)


def _price_candidates(result: dict[str, Any], category: str) -> list[dict[str, Any]]:
    title = _clean_web_text(result.get("title"))
    body = _clean_web_text(result.get("content"))
    content = f"{title}\n{body}" if title else body
    context_pattern = _PRICE_CONTEXTS.get(category)
    if context_pattern is None:
        return []
    candidates: list[dict[str, Any]] = []
    for match in _PRICE_PATTERN.finditer(content):
        preceding = content[max(0, match.start() - 48) : match.start()]
        trailing = content[match.end() : min(len(content), match.end() + 48)]
        if _RANGE_BEFORE.search(preceding) or _RANGE_AFTER.match(trailing):
            # Les bornes d'une fourchette ne sont pas un tarif unitaire.
            continue
        raw_currency = match.group("currency_before") or match.group("currency_after") or ""
        currency = _CURRENCY_CODES.get(raw_currency.lower())
        amount_text = match.group("amount_before") or match.group("amount_after")
        if not currency or not amount_text:
            continue
        amount = _parse_amount(amount_text)
        if amount is None or amount <= 0:
            continue
        sentence = _sentence_around(content, match.start(), match.end())
        sentence_matches = bool(context_pattern.search(sentence))
        if not sentence_matches:
            if not context_pattern.search(title):
                # Un mot de contexte présent dans une autre phrase (autre lieu,
                # autre section) ne suffit pas à qualifier ce montant.
                continue
            # Le titre peut qualifier un extrait court (« Musée — billets » :
            # « 70 MAD »), mais pas un montant qui appartient visiblement à une
            # autre catégorie tarifaire (ex. chambre sur une page restaurant).
            if any(
                other != category and pattern.search(sentence)
                for other, pattern in _PRICE_CONTEXTS.items()
            ):
                continue
        unit = _detect_price_unit(sentence)
        start = max(0, match.start() - 110)
        end = min(len(content), match.end() + 110)
        evidence = re.sub(r"\s+", " ", content[start:end]).strip()
        candidates.append(
            {
                "amount": amount,
                "currency": currency,
                "price": f"{amount:g} {currency}",
                "evidence": evidence[:500],
                "unit": unit or category,
                "price_unit": unit,
            }
        )
    return candidates


def _match_place_name(place: dict[str, Any], result: dict[str, Any]) -> bool:
    def match_key(value: Any) -> str:
        normalized = unicodedata.normalize("NFKD", str(value or ""))
        without_marks = "".join(
            character
            for character in normalized
            if not unicodedata.combining(character)
        )
        return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", without_marks.casefold())).strip()

    name = match_key(place.get("name"))
    if not name:
        return False
    text = match_key(
        " ".join(str(result.get(key) or "") for key in ("title", "content", "url"))
    )
    if _contains_phrase(name, text):
        return True

    # Pages often omit filler words from a venue name; require every distinctive
    # name token so a partial/common-word match cannot attach another venue's price.
    distinctive_tokens = [token for token in name.split() if len(token) >= 4]
    return len(distinctive_tokens) >= 2 and all(
        _contains_phrase(token, text) for token in distinctive_tokens
    )


def _match_transport_route(route: str, result: dict[str, Any]) -> bool:
    route_text = route.split(":", 1)[-1]
    endpoints = re.split(r"\s*(?:→|->|–|—)\s*", route_text, maxsplit=1)
    if len(endpoints) != 2:
        return False
    text = normalize_name_key(
        " ".join(str(result.get(key) or "") for key in ("title", "content", "url"))
    )
    normalized_endpoints = [normalize_name_key(endpoint) for endpoint in endpoints]
    return all(
        len(endpoint) >= 3 and _contains_phrase(endpoint, text)
        for endpoint in normalized_endpoints
    )


def enrich_places_with_tavily(
    places: list[dict[str, Any]],
    *,
    category: str,
    destination: str,
    preferences: str | None = None,
    currency: str | None = None,
    check_in_date: str | None = None,
    check_out_date: str | None = None,
    adults: int | None = None,
) -> dict[str, Any]:
    """Associe avec prudence les résultats Web exacts aux lieux géographiques OSM."""
    query = build_tourism_price_query(
        category,
        destination,
        place_names=[str(place.get("name") or "") for place in places],
        preferences=preferences,
        currency=currency,
        check_in_date=check_in_date,
        check_out_date=check_out_date,
        adults=adults,
    )
    search = search_web(query)
    if search.get("status") != "ok":
        return search

    retrieved_at = search.get("retrieved_at") or datetime.now(UTC).isoformat()
    enriched_count = 0
    for place in places:
        if not isinstance(place, dict) or place.get("price") not in (None, ""):
            continue
        matches = [
            result for result in search.get("results", []) if _match_place_name(place, result)
        ]
        quotes: list[dict[str, Any]] = []
        for result in matches:
            for candidate in _price_candidates(result, category):
                quotes.append({**candidate, "result": result})
        if not quotes:
            continue

        grouped: dict[tuple[float, str], list[dict[str, Any]]] = {}
        for quote in quotes:
            key = (quote["amount"], quote["currency"])
            grouped.setdefault(key, []).append(quote)
        if len(grouped) != 1:
            place["price_validation_status"] = "conflicting_sources"
            place["price_quote_candidates"] = [
                {
                    "price": quote["price"],
                    "source_url": quote["result"].get("url"),
                }
                for quote in quotes[:6]
            ]
            continue

        (amount, currency_code), same_quotes = next(iter(grouped.items()))
        domains = {
            str(urlsplit(str(quote["result"].get("url") or "")).hostname or "").lower()
            for quote in same_quotes
        }
        cross_checked = len({domain for domain in domains if domain}) >= 2
        chosen = same_quotes[0]
        source = chosen["result"]
        place.update(
            {
                "price": f"{amount:g} {currency_code}",
                "price_currency": currency_code,
                "price_source": "tavily_search",
                "price_source_name": source.get("title") or "Tavily Search",
                "price_source_url": source.get("url"),
                "price_retrieved_at": retrieved_at,
                "price_reliability": "cross_checked" if cross_checked else "unverified",
                "price_validation_status": (
                    "cross_checked_not_official" if cross_checked else "single_source_unverified"
                ),
                "price_evidence": chosen.get("evidence"),
                "price_unit": chosen.get("price_unit"),
                "price_quantity": _price_quantity(chosen.get("price_unit"), adults),
            }
        )
        enriched_count += 1

    search["enriched_places"] = enriched_count
    return search


def enrich_transport_item_with_tavily(
    item: dict[str, Any],
    *,
    destination: str,
    mode: str | None = None,
    preferences: str | None = None,
    currency: str | None = None,
    adults: int | None = None,
) -> dict[str, Any]:
    """Recherche un tarif de transport d'un trajet, sans jamais le confirmer."""
    if item.get("price") not in (None, ""):
        return {"status": "skipped", "results": []}
    route = str(item.get("name") or "trajet touristique")
    route_label = route.split(":", 1)[-1].strip() or route
    route_phrase = re.sub(
        r"\s*(?:→|->|–|—)\s*",
        " à ",
        route_label,
    ).strip()
    mode_text = f" {mode}" if mode else " bus, taxi et transport public"
    query = build_tourism_price_query(
        "transport",
        destination,
        place_names=[route_phrase or route_label],
        preferences=f"{mode_text}; {preferences or ''}",
        currency=currency,
    )
    search = search_web(query, max_results=5)
    if search.get("status") != "ok":
        return search
    quotes: list[dict[str, Any]] = []
    for result in search.get("results", []):
        # Le trajet est ancré dans la requête. Il doit rester présent dans le
        # contenu, ou le résultat ne peut pas chiffrer ce segment précis.
        if not _match_transport_route(route, result):
            continue
        for candidate in _price_candidates(result, "transport"):
            quotes.append({**candidate, "result": result})
    unique = {(quote["amount"], quote["currency"]) for quote in quotes}
    if len(unique) == 1 and quotes:
        amount, currency_code = next(iter(unique))
        domains = {
            str(urlsplit(str(quote["result"].get("url") or "")).hostname or "").lower()
            for quote in quotes
        }
        checked = len({domain for domain in domains if domain}) >= 2
        quote = quotes[0]
        item.update(
            {
                "price": f"{amount:g} {currency_code}",
                "price_currency": currency_code,
                "price_source": "tavily_search",
                "price_source_name": quote["result"].get("title") or "Tavily Search",
                "price_source_url": quote["result"].get("url"),
                "price_retrieved_at": search.get("retrieved_at"),
                "price_reliability": "cross_checked" if checked else "unverified",
                "price_validation_status": (
                    "cross_checked_not_official" if checked else "single_source_unverified"
                ),
                "price_evidence": quote["evidence"],
                "price_unit": quote.get("price_unit"),
                "price_quantity": _price_quantity(quote.get("price_unit"), adults),
            }
        )
    elif len(unique) > 1:
        item["price_validation_status"] = "conflicting_sources"
        item["price_quote_candidates"] = [
            {
                "price": quote["price"],
                "source_url": quote["result"].get("url"),
            }
            for quote in quotes[:6]
        ]
    search["enriched_transport_items"] = int(item.get("price_source") == "tavily_search")
    return search


def enrich_program_transport_with_tavily(
    program: dict[str, Any],
    *,
    preferences: str | None = None,
) -> dict[str, Any]:
    """Enrichit les segments sans tarif officiel, avec un plafond par séjour."""
    destination = str(program.get("destination") or "").strip()
    if not destination:
        return program
    mode = str(program.get("travel_mode") or "").strip() or None
    currency = str(program.get("currency") or "").strip() or None
    try:
        adults = int(program.get("adults") or 1)
    except (TypeError, ValueError):
        adults = 1
    lookups = 0
    for day in program.get("items") or []:
        if not isinstance(day, dict):
            continue
        for item in day.get("transport_items") or []:
            if not isinstance(item, dict) or item.get("price") not in (None, ""):
                continue
            if lookups >= 8:
                return program
            lookups += 1
            try:
                enrich_transport_item_with_tavily(
                    item,
                    destination=destination,
                    mode=mode,
                    preferences=preferences,
                    currency=currency,
                    adults=adults,
                )
            except Exception as exc:  # noqa: BLE001 - un segment non chiffré ne bloque pas
                logger.warning("Enrichissement transport Tavily ignoré : {}", exc)
    return program
