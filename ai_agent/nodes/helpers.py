"""Utilitaires partagés par les nœuds LangGraph."""

import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from loguru import logger

from ai_agent.context import sanitize_history
from ai_agent.llm import get_llm, llm_is_configured
from tools.budget import DEFAULT_CURRENCY, normalize_currency
from tools.normalization import (
    normalize_name_key,
    simplify_address,
    strip_non_latin,
)


def get_llm_from_config(config: dict[str, Any] | None) -> BaseChatModel | None:
    """Récupère le LLM injecté via la config LangGraph, sinon l'instancie.

    Permet aux tests d'injecter un faux LLM via
    `config={"configurable": {"llm": fake_llm}}` et de désactiver le LLM
    avec `{"configurable": {"use_llm": False}}`.
    """
    configurable = (config or {}).get("configurable", {})
    injected = configurable.get("llm")
    if injected is not None:
        return injected
    if configurable.get("use_llm", True) is False:
        return None
    if not llm_is_configured():
        return None
    try:
        temperature = configurable.get("temperature")
        return get_llm(temperature=temperature)
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM indisponible pour le nœud: {}", exc)
        return None


def response_language_instruction(language: str) -> str:
    """Construit une consigne explicite de langue pour la réponse utilisateur."""
    instructions = {
        "fr": "français",
        "en": "anglais",
        "ar": "arabe",
    }
    if language == "darija":
        return "Réponds uniquement en darija marocaine."
    return (
        "Réponds uniquement en "
        f"{instructions.get(language, 'la langue utilisée par l’utilisateur')}."
    )


def invoke_llm_text(
    llm: BaseChatModel | None,
    system_prompt: str,
    human_prompt: str,
    fallback: str,
) -> str:
    """Appelle le LLM et retourne son texte, ou un message de repli."""
    if llm is None:
        return fallback
    try:
        response = llm.invoke([("system", system_prompt), ("human", human_prompt)])
        content = response.content
        if isinstance(content, list):
            content = " ".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in content
            )
        text = str(content).strip()
        return text or fallback
    except Exception as exc:  # noqa: BLE001
        logger.warning("Appel LLM en échec, utilisation du repli: {}", exc)
        return fallback


_CATEGORY_LABELS: dict[str, tuple[str, str]] = {
    "museum": ("musée", "museum"),
    "attraction": ("attraction", "attraction"),
    "monument": ("monument", "monument"),
    "memorial": ("mémorial", "memorial"),
    "historic": ("site historique", "historic site"),
    "castle": ("forteresse", "castle"),
    "fort": ("forteresse", "fort"),
    "archaeological_site": ("site archéologique", "archaeological site"),
    "ruins": ("ruines", "ruins"),
    "viewpoint": ("point de vue", "viewpoint"),
    "garden": ("jardin", "garden"),
    "park": ("parc", "park"),
    "nature_reserve": ("réserve naturelle", "nature reserve"),
    "natural": ("site naturel", "natural site"),
    "secondary": ("site naturel", "natural site"),
    "tertiary": ("site naturel", "natural site"),
    "track": ("site naturel", "natural site"),
    "path": ("site naturel", "natural site"),
    "beach": ("plage", "beach"),
    "beach_resort": ("station balnéaire", "seaside resort"),
    "marina": ("marina", "marina"),
    "zoo": ("zoo", "zoo"),
    "theme_park": ("parc à thèmes", "theme park"),
    "artwork": ("œuvre d'art", "artwork"),
    "gallery": ("galerie", "gallery"),
    "place_of_worship": ("lieu de culte", "place of worship"),
    "mosque": ("mosquée", "mosque"),
    "restaurant": ("restaurant", "restaurant"),
    "cafe": ("café", "café"),
    "fast_food": ("restauration rapide", "fast food"),
    "bar": ("bar", "bar"),
    "pub": ("pub", "pub"),
    "hotel": ("hôtel", "hotel"),
    "hostel": ("auberge", "hostel"),
    "guest_house": ("maison d'hôtes", "guest house"),
    "motel": ("motel", "motel"),
    "apartment": ("appartement", "apartment"),
    "camp_site": ("camping", "campsite"),
    "caravan_site": ("aire de camping-car", "caravan site"),
    "chalet": ("chalet", "chalet"),
    "alpine_hut": ("refuge", "mountain hut"),
    "sports_centre": ("complexe sportif", "sports centre"),
    "water_park": ("parc aquatique", "water park"),
    "bowling_alley": ("bowling", "bowling alley"),
    "fitness_centre": ("salle de sport", "fitness centre"),
    "golf_course": ("golf", "golf course"),
    "amusement_arcade": ("salle de jeux", "amusement arcade"),
    "escape_game": ("escape game", "escape room"),
    "activity": ("activité", "activity"),
    "leisure": ("loisir", "leisure"),
    "place": ("lieu", "place"),
}

_UNKNOWN_CATEGORY_LABELS = ("lieu touristique", "tourist place")
_ARABIC_CATEGORY_LABELS = {
    "museum": "متحف",
    "attraction": "معلم سياحي",
    "monument": "نصب تذكاري",
    "memorial": "نصب تذكاري",
    "historic": "موقع تاريخي",
    "castle": "قلعة",
    "fort": "حصن",
    "archaeological_site": "موقع أثري",
    "ruins": "أطلال",
    "viewpoint": "نقطة مشاهدة",
    "garden": "حديقة",
    "park": "منتزه",
    "nature_reserve": "محمية طبيعية",
    "beach": "شاطئ",
    "beach_resort": "منتجع ساحلي",
    "marina": "مرسى",
    "zoo": "حديقة حيوان",
    "theme_park": "مدينة ملاهٍ",
    "gallery": "معرض",
    "place_of_worship": "مكان عبادة",
    "mosque": "مسجد",
    "restaurant": "مطعم",
    "cafe": "مقهى",
    "fast_food": "وجبات سريعة",
    "bar": "حانة",
    "hotel": "فندق",
    "hostel": "نزل",
    "guest_house": "دار ضيافة",
    "apartment": "شقة",
    "camp_site": "مخيم",
    "activity": "نشاط",
    "leisure": "ترفيه",
    "place": "مكان",
}
_DARIJA_CATEGORY_LABELS = {
    "museum": "mte7af",
    "attraction": "ma3lam siyahi",
    "monument": "monument",
    "historic": "blasa tarikhiya",
    "garden": "jnan",
    "park": "parc",
    "beach": "b7ar",
    "restaurant": "mat3am",
    "cafe": "9ahwa",
    "hotel": "funduq",
    "hostel": "auberge",
    "activity": "nchate",
    "place": "blasa",
}


def category_label(category: str | None, language: str = "fr") -> str:
    """Traduit une catégorie OSM technique en libellé voyageur lisible."""
    key = normalize_name_key(category)
    labels = _CATEGORY_LABELS.get(key, _UNKNOWN_CATEGORY_LABELS)
    if language == "en":
        return labels[1]
    if language == "ar":
        return _ARABIC_CATEGORY_LABELS.get(key, "مكان سياحي")
    if language == "darija":
        return _DARIJA_CATEGORY_LABELS.get(key, "blasa siyahiya")
    return labels[0]


def display_place_name(name: str | None) -> str:
    """Nom lisible d'un lieu (sans les traductions en écriture non latine)."""
    raw = str(name or "").strip()
    if not raw:
        return "Lieu sans nom"
    cleaned = strip_non_latin(raw)
    return re.sub(r"\s+", " ", cleaned).strip() or raw


def place_address(place: dict[str, Any]) -> str | None:
    """Adresse courte du lieu, sans hiérarchie administrative technique."""
    address = place.get("address")
    city = place.get("city")
    name = place.get("name")
    simplified = simplify_address(
        str(address) if address else None,
        city=str(city) if city else None,
        place_name=str(name) if name else None,
    )
    if simplified:
        return simplified
    if city:
        return strip_non_latin(str(city))
    return None


def place_gps(place: dict[str, Any]) -> str | None:
    """Coordonnées GPS formatées lorsque le lieu est géolocalisé."""
    latitude = place.get("latitude")
    longitude = place.get("longitude")
    if latitude is None or longitude is None:
        return None
    try:
        return f"{float(latitude):.5f}, {float(longitude):.5f}"
    except (TypeError, ValueError):
        return None


def short_place_description(place: dict[str, Any], language: str = "fr") -> str:
    """Description touristique courte, sans inventer d'information absente."""
    description = place.get("description")
    if isinstance(description, str) and description.strip():
        cleaned = strip_non_latin(description)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if len(cleaned) > 180:
            cleaned = cleaned[:177].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        if cleaned:
            return cleaned

    label = category_label(place.get("category"), language)
    city = place.get("city")
    if isinstance(city, str) and city.strip():
        city_text = strip_non_latin(city)
        if language == "en":
            return f"{label.capitalize()} in {city_text}."
        if language == "ar":
            return f"{label} في {city_text}."
        if language == "darija":
            return f"{label.capitalize()} fـ {city_text}."
        return f"{label.capitalize()} à {city_text}."
    return f"{label.capitalize()}."


def format_place_entry(
    index: int,
    place: dict[str, Any],
    language: str = "fr",
) -> str:
    """Présente un lieu avec nom, catégorie, description, adresse et GPS."""
    name = display_place_name(place.get("name"))
    label = category_label(place.get("category"), language)
    lines = [f"{index}. {name} — {label}"]
    lines.append(f"   {short_place_description(place, language)}")

    details: list[str] = []
    if place.get("cuisine"):
        cuisine_prefix = {
            "en": "Cuisine: ",
            "ar": "المطبخ: ",
            "darija": "lmakla: ",
        }.get(language, "Cuisine : ")
        details.append(
            cuisine_prefix
            + strip_non_latin(str(place["cuisine"]))
        )
    if place.get("price"):
        price_text = str(place["price"])
        currency = place.get("price_currency")
        if currency and currency not in price_text:
            price_text = f"{price_text} {currency}"
        price_prefix = {
            "en": "Listed price: ",
            "ar": "السعر المذكور: ",
            "darija": "taman li mktoub: ",
        }.get(language, "Prix indiqué : ")
        details.append(price_prefix + price_text)
    if place.get("opening_hours"):
        hours_prefix = {
            "en": "Opening hours: ",
            "ar": "ساعات العمل: ",
            "darija": "sa3at lkhdma: ",
        }.get(language, "Horaires : ")
        details.append(
            hours_prefix
            + strip_non_latin(str(place["opening_hours"]))
        )
    if place.get("availability"):
        availability_prefix = {
            "en": "Availability: ",
            "ar": "التوافر: ",
            "darija": "wach kayn: ",
        }.get(language, "Disponibilité : ")
        details.append(
            availability_prefix
            + strip_non_latin(str(place["availability"]))
        )
    if details:
        lines.append("   " + " · ".join(details))

    address = place_address(place)
    if address:
        prefix = {
            "en": "Address: ",
            "ar": "العنوان: ",
            "darija": "l3onwan: ",
        }.get(language, "Adresse : ")
        lines.append(f"   {prefix}{address}")
    gps = place_gps(place)
    if gps:
        gps_prefix = {
            "en": "GPS: ",
            "ar": "الإحداثيات: ",
            "darija": "GPS: ",
        }.get(language, "GPS : ")
        lines.append(f"   {gps_prefix}{gps}")
    return "\n".join(lines)


def format_places_context(places: list[dict[str, Any]]) -> str:
    """Met en forme une liste de lieux pour le prompt du LLM.

    Le contexte reste factuel et compact : les longs ``display_name`` OSM et
    les champs techniques sont remplacés par une adresse simplifiée et un
    libellé de catégorie lisible.
    """
    lines: list[str] = []
    for index, place in enumerate(places, start=1):
        details = [
            f"{index}. {display_place_name(place.get('name'))}",
            f"catégorie: {category_label(place.get('category'))}",
        ]
        city = place.get("city")
        if city:
            details.append(f"ville: {strip_non_latin(str(city))}")
        address = place_address(place)
        if address:
            details.append(f"adresse: {address}")
        description = place.get("description")
        if description:
            details.append(f"description: {strip_non_latin(str(description))[:180]}")
        if place.get("cuisine"):
            details.append(f"cuisine: {place['cuisine']}")
        if place.get("website"):
            details.append(f"site: {place['website']}")
        if place.get("opening_hours"):
            details.append(f"horaires: {place['opening_hours']}")
        if place.get("price"):
            price_text = str(place["price"])
            currency = place.get("price_currency")
            if currency and currency not in price_text:
                price_text = f"{price_text} {currency}"
            if place.get("price_reliability") in {"unverified", "cross_checked"}:
                price_text += " (estimation Web non confirmée)"
            details.append(f"prix: {price_text}")
            if place.get("price_validation_status"):
                details.append(f"validation prix: {place['price_validation_status']}")
            price_source_name = place.get("price_source_name")
            price_source_url = place.get("price_source_url")
            if price_source_name or price_source_url:
                price_source = str(price_source_name or "Source tarifaire")
                if price_source_url:
                    price_source = f"{price_source} ({price_source_url})"
                details.append(f"source prix: {price_source}")
            if place.get("price_evidence"):
                details.append(f"preuve tarifaire: {str(place['price_evidence'])[:300]}")
        if place.get("availability"):
            details.append(f"disponibilité: {place['availability']}")
        source_name = place.get("source_name") or place.get("source")
        source_url = place.get("source_url")
        if source_name or source_url:
            source_text = str(source_name or "OpenStreetMap")
            if source_url:
                source_text = f"{source_text} ({source_url})"
            details.append(f"source: {source_text}")
        gps = place_gps(place)
        if gps:
            details.append(f"GPS: {gps}")
        lines.append(" | ".join(details))
    return "\n".join(lines) if lines else "Aucun lieu disponible."


def append_sources(
    response: str,
    places: list[dict[str, Any]],
) -> str:
    """Ajoute les liens de source absents de la réponse destinée à l'utilisateur."""
    link_lines: list[str] = []
    seen_urls: set[str] = set()
    for place in places:
        source_url = place.get("price_source_url") or place.get("source_url")
        if not isinstance(source_url, str) or not source_url:
            continue
        if source_url in seen_urls or source_url in response:
            continue
        seen_urls.add(source_url)
        source_name = str(
            place.get("price_source_name")
            or place.get("source_name")
            or place.get("source")
            or "OpenStreetMap"
        )
        place_name = str(place.get("name") or "Source")
        link_lines.append(f"- [{source_name} — {place_name}]({source_url})")
    if not link_lines:
        return response
    return f"{response}\n\nSources :\n" + "\n".join(link_lines)


def record_exchange(
    history: list[dict[str, str]] | None,
    query: str,
    response: str,
    *,
    max_messages: int = 20,
) -> list[dict[str, str]]:
    """Ajoute l'échange courant à l'historique persistant de la conversation."""
    cleaned = sanitize_history(history, max_messages=max_messages)
    cleaned.append(
        {
            "role": "user",
            "content": (query or "").strip()[:4000],
        }
    )
    cleaned.append(
        {
            "role": "assistant",
            "content": (response or "").strip()[:4000],
        }
    )
    return cleaned[-max_messages:] if max_messages > 0 else cleaned


def resolve_currency(value: Any) -> str:
    """Retourne une devise supportée, sinon la devise par défaut de l'application.

    Utilisé uniquement par les nœuds conversationnels lorsqu'aucune devise
    n'est fournie (les outils budgétaires stricts exigent, eux, une devise
    explicite et valide). La valeur par défaut documentée est ``MAD``.
    """
    normalized = normalize_currency(None if value is None else str(value))
    return normalized or DEFAULT_CURRENCY
