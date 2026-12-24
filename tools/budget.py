"""Outil de calcul et de validation du budget touristique.

Le calcul distingue strictement :
- les prix **explicitement fournis** par une source (ex. ``price="120 MAD"``) ;
- les éléments dont le prix est **inconnu** (aucune invention de tarif) ;
- une estimation indicative optionnelle, clairement identifiée comme une
  hypothèse par défaut, utile lorsque la source ne fournit aucun prix.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

DEFAULT_DAILY_LODGING = 60.0
DEFAULT_DAILY_FOOD = 30.0
DEFAULT_DAILY_ACTIVITIES = 20.0
DEFAULT_DAILY_TRANSPORT = 10.0

SUPPORTED_CURRENCIES = ("MAD", "EUR", "USD", "GBP", "CHF", "CAD")
DEFAULT_CURRENCY = "MAD"

_CURRENCY_ALIASES = {
    "€": "EUR",
    "eur": "EUR",
    "euro": "EUR",
    "euros": "EUR",
    "$": "USD",
    "us$": "USD",
    "usd": "USD",
    "dollar": "USD",
    "dollars": "USD",
    "mad": "MAD",
    "dh": "MAD",
    "dhs": "MAD",
    "dirham": "MAD",
    "dirhams": "MAD",
    "£": "GBP",
    "gbp": "GBP",
    "pound": "GBP",
    "pounds": "GBP",
    "livre": "GBP",
    "livres": "GBP",
    "chf": "CHF",
    "franc suisse": "CHF",
    "francs suisses": "CHF",
    "cad": "CAD",
    "c$": "CAD",
    "dollar canadien": "CAD",
    "dollars canadiens": "CAD",
}

_FREE_VALUES = {"gratuit", "gratuite", "free", "libre"}

BudgetStatus = Literal["within_budget", "over_budget", "unverified"]
ResultStatus = Literal["ok", "error"]


class BudgetResult(BaseModel):
    """Résultat structuré du calcul et de la validation budgétaire."""

    tool: str = "calculate_trip_budget"
    destination: str
    days: int
    budget: float | None = None
    currency: str = ""
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: ResultStatus = "ok"
    budget_status: BudgetStatus = "unverified"
    known_items: list[dict[str, Any]] = Field(default_factory=list)
    missing_price_items: list[str] = Field(default_factory=list)
    known_total: float | None = None
    remaining: float | None = None
    indicative_estimate: dict[str, Any] | None = None
    indicative_status: BudgetStatus | None = None
    notes: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """Version JSON sérialisable, adaptée à l'agent et à l'API."""
        return self.model_dump(mode="json")


def normalize_currency(value: str | None) -> str | None:
    """Normalise une devise supportée (symbole ou alias) en code ISO.

    Retourne ``None`` pour une devise absente, vide ou non prise en charge :
    aucun code par défaut n'est inventé.
    """
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    alias = _CURRENCY_ALIASES.get(cleaned.lower())
    if alias:
        return alias
    upper = cleaned.upper()
    return upper if upper in SUPPORTED_CURRENCIES else None


def _parse_price(
    price: Any,
    *,
    item_currency: str | None = None,
    target_currency: str | None = None,
) -> tuple[float | None, str | None, bool]:
    """Retourne ``(montant, devise, convertible)`` sans jamais inventer.

    Une devise cible absente ou non supportée, une devise d'élément explicite
    mais inconnue ou un montant ambigu ne sont pas interprétés. Les fourchettes
    (``10-20``) ne sont pas interprétées non plus. Un prix dans une autre
    devise n'est pas converti faute de taux de change fiable fourni par la
    source.
    """
    target = normalize_currency(target_currency)
    if target is None:
        return None, None, False

    raw_item_currency = (
        str(item_currency).strip() if item_currency is not None else ""
    )
    if raw_item_currency:
        item_normalized = normalize_currency(raw_item_currency)
        if item_normalized is None:
            return None, None, False
    else:
        item_normalized = None
    currency = item_normalized or target
    if price is None or isinstance(price, bool):
        return None, currency, False
    if isinstance(price, (int, float)):
        amount = float(price)
        return (
            (amount, currency, True)
            if currency == target
            else (amount, currency, False)
        )

    text = str(price).strip()
    if not text:
        return None, currency, False
    normalized = text.lower()
    if normalized in _FREE_VALUES:
        return 0.0, target, True

    match = re.fullmatch(
        r"(\d+(?:[.,]\d+)?)\s*([A-Za-z€$£]{0,6})?",
        text,
    )
    if not match:
        return None, currency, False
    amount = float(match.group(1).replace(",", "."))
    inline_token = (match.group(2) or "").strip()
    if inline_token:
        inline_currency = normalize_currency(inline_token)
        if inline_currency is None:
            return None, None, False
        if item_normalized and item_normalized != inline_currency:
            return None, inline_currency, False
        currency = inline_currency
    convertible = currency == target
    return amount, currency, convertible


def parse_price(
    price: Any,
    *,
    item_currency: str | None = None,
    target_currency: str | None = None,
) -> tuple[float | None, str | None, bool]:
    """Analyse un prix sans l'inventer ni convertir sans taux fiable.

    Retourne ``(montant, devise, convertible)``. Une devise cible ou une devise
    d'élément non supportée est rejetée. Un prix dans une autre devise que la
    devise cible n'est pas converti (``convertible=False``).
    """
    return _parse_price(
        price,
        item_currency=item_currency,
        target_currency=target_currency,
    )


def _item_label(item: dict[str, Any], index: int) -> str:
    name = str(item.get("name") or "").strip()
    category = str(item.get("category") or "").strip()
    if name and category:
        return f"{name} ({category})"
    if name:
        return name
    if category:
        return f"Élément {index} ({category})"
    return f"Élément {index}"


def calculate_trip_budget(
    destination: str,
    *,
    days: int = 3,
    budget: float | None = None,
    currency: str | None = None,
    items: list[dict[str, Any]] | None = None,
) -> BudgetResult:
    """Calcule le coût des éléments explicitement tarifés et valide le budget.

    - ``known_total`` additionne uniquement les prix réellement fournis dans la
      devise cible ; ``None`` si aucun prix exploitable n'est disponible.
    - Les éléments sans prix (ou dans une autre devise) sont listés dans
      ``missing_price_items``.
    - ``budget_status`` n'affirme ``within_budget``/``over_budget`` que lorsque
      tous les éléments fournis possèdent un prix exploitable ; sinon il vaut
      ``unverified``.
    - ``indicative_estimate`` fournit une estimation clairement indicative
      (hypothèses par défaut), sans la présenter comme un prix réel.
    """
    retrieved_at = datetime.now(UTC)
    cleaned_destination = (destination or "").strip()
    try:
        duration = int(days)
    except (TypeError, ValueError):
        duration = 0
    target_currency = normalize_currency(currency)
    budget_value = float(budget) if budget is not None else None

    errors: list[str] = []
    if not cleaned_destination:
        errors.append("Le nom de la destination est obligatoire.")
    if target_currency is None:
        supported = ", ".join(SUPPORTED_CURRENCIES)
        if currency is None or str(currency).strip() == "":
            errors.append(
                f"La devise est obligatoire. Devises supportées : {supported}."
            )
        else:
            errors.append(
                f"Devise non prise en charge : {str(currency).strip()!r}. "
                f"Devises supportées : {supported}."
            )
    if duration < 1 or duration > 365:
        errors.append("La durée du séjour doit être comprise entre 1 et 365 jours.")
    if budget_value is not None and budget_value < 0:
        errors.append("Le budget ne peut pas être négatif.")

    if errors:
        return BudgetResult(
            destination=cleaned_destination,
            days=duration,
            budget=budget_value,
            currency=target_currency or "",
            retrieved_at=retrieved_at,
            status="error",
            budget_status="unverified",
            errors=errors,
        )

    known_items: list[dict[str, Any]] = []
    missing_items: list[str] = []
    notes: list[str] = []
    total = 0.0
    has_known = False

    for index, item in enumerate(items or [], start=1):
        if not isinstance(item, dict):
            continue
        label = _item_label(item, index)
        amount, item_currency, convertible = _parse_price(
            item.get("price"),
            item_currency=item.get("price_currency"),
            target_currency=target_currency,
        )
        if item.get("price") is None or amount is None:
            missing_items.append(label)
            continue
        if not convertible:
            missing_items.append(label)
            notes.append(
                f"Prix non converti pour {label} : devise {item_currency or 'inconnue'} "
                f"différente de {target_currency}."
            )
            continue
        has_known = True
        total += amount
        source_url = item.get("price_source_url") or item.get("source_url")
        source_name = (
            item.get("price_source_name")
            or item.get("source_name")
            or item.get("source")
        )
        reliability = item.get("price_reliability")
        if not reliability:
            if not source_url:
                reliability = "unverified"
            elif "openstreetmap.org" in str(source_url):
                reliability = "open_data"
            else:
                reliability = "declared"
        known_items.append(
            {
                "name": label,
                "category": item.get("category"),
                "price": amount,
                "currency": target_currency,
                "source_url": source_url,
                "source_name": source_name,
                "price_source": item.get("price_source") or reliability,
                "reliability": reliability,
                "verified": bool(source_url) or amount == 0.0,
                "retrieved_at": (
                    item.get("price_retrieved_at")
                    or item.get("retrieved_at")
                ),
            }
        )

    known_total = round(total, 2) if has_known else None

    if budget_value is None:
        budget_status: BudgetStatus = "unverified"
        notes.append("Aucun budget cible n'a été fourni : validation impossible.")
    elif known_total is not None and not missing_items:
        budget_status = (
            "within_budget" if known_total <= budget_value else "over_budget"
        )
    else:
        budget_status = "unverified"
        if missing_items:
            notes.append(
                "Budget non validé : certains éléments n'ont pas de prix "
                "explicite dans la source."
            )
        else:
            notes.append("Aucun élément tarifé n'a été fourni pour le calcul.")

    remaining = (
        round(budget_value - known_total, 2)
        if budget_value is not None and known_total is not None
        else None
    )

    lodging = round(DEFAULT_DAILY_LODGING * duration, 2)
    food = round(DEFAULT_DAILY_FOOD * duration, 2)
    activities = round(DEFAULT_DAILY_ACTIVITIES * duration, 2)
    transport = round(DEFAULT_DAILY_TRANSPORT * duration, 2)
    estimate_total = round(lodging + food + activities + transport, 2)
    indicative_estimate = {
        "currency": target_currency,
        "days": duration,
        "lodging": lodging,
        "food": food,
        "activities": activities,
        "transport": transport,
        "total": estimate_total,
        "assumptions": {
            "daily_lodging": DEFAULT_DAILY_LODGING,
            "daily_food": DEFAULT_DAILY_FOOD,
            "daily_activities": DEFAULT_DAILY_ACTIVITIES,
            "daily_transport": DEFAULT_DAILY_TRANSPORT,
        },
        "is_estimate": True,
        "note": (
            "Ordres de grandeur indicatifs par défaut : aucun prix réel n'est "
            "inventé ni garanti."
        ),
    }
    indicative_status: BudgetStatus | None = None
    if budget_value is not None:
        indicative_status = (
            "within_budget" if estimate_total <= budget_value else "over_budget"
        )

    return BudgetResult(
        destination=cleaned_destination,
        days=duration,
        budget=budget_value,
        currency=target_currency,
        retrieved_at=retrieved_at,
        status="ok",
        budget_status=budget_status,
        known_items=known_items,
        missing_price_items=missing_items,
        known_total=known_total,
        remaining=remaining,
        indicative_estimate=indicative_estimate,
        indicative_status=indicative_status,
        notes=notes,
    )
