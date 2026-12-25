"""Composants réutilisables d'affichage d'un itinéraire jour par jour."""

from __future__ import annotations

from html import escape
from typing import Any
from urllib.parse import quote, urlparse

import streamlit as st

from frontend.components.icons import lucide_icon
from tools.routing import normalize_routing_url

_SLOT_LABELS = {
    "accommodation": ("Hébergement", "bed-double"),
    "activity": ("Activité & lieu touristique", "ticket"),
    "restaurant": ("Restauration", "utensils"),
}

_SLOT_TONES = {
    "restaurant": "food",
    "accommodation": "stay",
    "activity": "activity",
}


def _has_coordinates(place: dict[str, Any]) -> bool:
    """Indique si un lieu possède une latitude et une longitude valides."""
    latitude = place.get("latitude")
    longitude = place.get("longitude")
    return (
        isinstance(latitude, (int, float))
        and isinstance(longitude, (int, float))
        and not isinstance(latitude, bool)
        and not isinstance(longitude, bool)
        and -90 <= float(latitude) <= 90
        and -180 <= float(longitude) <= 180
    )


def _navigation_url(place: dict[str, Any]) -> str | None:
    """Construit un lien d'itinéraire vers le lieu (coordonnées ou adresse)."""
    if _has_coordinates(place):
        latitude = float(place["latitude"])
        longitude = float(place["longitude"])
        return (
            "https://www.google.com/maps/dir/?api=1&destination="
            f"{latitude:.5f},{longitude:.5f}"
        )
    address = place.get("address")
    if isinstance(address, str) and address.strip():
        return (
            "https://www.google.com/maps/search/?api=1&query="
            f"{quote(address.strip(), safe='')}"
        )
    return None


def _action_link(
    url: str,
    label: str,
    *,
    icon: str | None = None,
    primary: bool = False,
) -> str:
    """Construit un lien d'action (pilule) avec icône optionnelle."""
    icon_html = f'{lucide_icon(icon, size=13)}' if icon else ""
    class_name = "itinerary-action-primary" if primary else "itinerary-action"
    return (
        f'<a class="{class_name}" href="{escape(url, quote=True)}" '
        f'target="_blank" rel="noopener noreferrer">{icon_html}'
        f"<span>{escape(label)}</span></a>"
    )


def _safe_url(value: Any) -> str | None:
    """Retourne une URL http(s) valide ou None."""
    if not isinstance(value, str):
        return None
    url = normalize_routing_url(value.strip())
    if not isinstance(url, str) or not url:
        return None
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return url


def _format_price(place: dict[str, Any]) -> str | None:
    price = place.get("price")
    if price is None or price == "":
        return None
    text = str(price)
    currency = place.get("price_currency")
    if currency and str(currency) not in text:
        text = f"{text} {currency}"
    return text


def _price_status(place: dict[str, Any]) -> str:
    """Décrit le niveau de preuve du tarif sans transformer une absence en prix."""
    if place.get("price") in (None, ""):
        return "Prix non communiqué par la source"
    reliability = str(place.get("price_reliability") or "").lower()
    if reliability in {"official", "official_website"}:
        return "Tarif confirmé par une source officielle"
    if reliability == "free_mode":
        return "Gratuit (mode de déplacement)"
    if reliability in {"estimate", "estimated", "indicative"} or place.get("is_estimate"):
        return "Coût estimé"
    if reliability == "cross_checked":
        return "Prix recoupé sur plusieurs sources, à confirmer"
    if reliability in {"declared", "open_data", "unverified"}:
        return "Prix estimé depuis une source, à confirmer"
    return "Prix estimé, source à confirmer"


def _price_status_key(place: dict[str, Any]) -> str:
    if place.get("price") in (None, ""):
        return "unavailable"
    reliability = str(place.get("price_reliability") or "").lower()
    return (
        "confirmed"
        if reliability in {"official", "official_website", "free_mode"}
        else "estimated"
    )


def _price_badge_html(place: dict[str, Any]) -> str:
    """Affiche montant et fiabilité sans ambiguïté, y compris les prix absents."""
    status = _price_status_key(place)
    status_label = {
        "confirmed": "Confirmé",
        "estimated": "Estimé",
        "unavailable": "Non communiqué",
    }[status]
    amount = _format_price(place) or "Non communiqué par la source"
    return (
        f'<div class="itinerary-price-row itinerary-price-{status}" '
        f'title="{escape(_price_status(place), quote=True)}">'
        f'<span class="itinerary-price-amount">{lucide_icon("wallet", size=13)}'
        f'<strong>{escape(amount)}</strong></span>'
        f'<span class="itinerary-price-status">{status_label}</span>'
        "</div>"
    )


def _place_card_html(place: dict[str, Any]) -> str:
    """Construit la carte HTML d'un lieu d'une journée."""
    name = escape(str(place.get("name") or "Lieu sans nom"))
    category = str(place.get("category") or "").replace("_", " ").strip()
    category_html = (
        f'<span class="itinerary-category">{escape(category)}</span>'
        if category
        else ""
    )

    meta_parts: list[tuple[str, str]] = []
    if place.get("address"):
        meta_parts.append(("map-pin", escape(str(place["address"]))))
    if _has_coordinates(place):
        meta_parts.append(
            (
                "compass",
                f"{float(place['latitude']):.5f}, {float(place['longitude']):.5f}",
            )
        )
    if place.get("cuisine"):
        meta_parts.append(
            ("utensils", f"Cuisine : {escape(str(place['cuisine']))}")
        )
    if place.get("opening_hours"):
        meta_parts.append(
            ("map-pin", f"Horaires : {escape(str(place['opening_hours']))}")
        )
    retrieved_at = place.get("price_retrieved_at")
    if retrieved_at:
        meta_parts.append(("clock", f"Tarif récupéré le : {escape(str(retrieved_at))}"))
    for extra in place.get("extra_meta") or []:
        if str(extra).strip():
            meta_parts.append(("link", escape(str(extra))))

    links: list[str] = []
    navigation_url = _navigation_url(place)
    if navigation_url:
        links.append(
            _action_link(
                navigation_url,
                "Itinéraire",
                icon="route",
                primary=True,
            )
        )
    website = _safe_url(place.get("website"))
    if website:
        links.append(_action_link(website, "Site web", icon="link"))
    source_url = _safe_url(place.get("source_url"))
    if source_url:
        source_name = str(
            place.get("source_name") or place.get("source") or "Voir la source"
        )
        links.append(_action_link(source_url, source_name, icon="link"))
    price_source_url = _safe_url(place.get("price_source_url"))
    if price_source_url and price_source_url != source_url:
        price_source_name = str(
            place.get("price_source_name") or "Source du prix"
        )
        links.append(
            _action_link(price_source_url, price_source_name, icon="wallet")
        )

    meta_html = ""
    if meta_parts:
        items = "".join(
            '<span class="itinerary-meta-item">'
            f"{lucide_icon(icon_name, size=12)}"
            f"<span>{text}</span></span>"
            for icon_name, text in meta_parts
        )
        meta_html = f'<div class="itinerary-meta">{items}</div>'

    description = place.get("description") or place.get("summary")
    description_html = (
        f'<p class="itinerary-place-desc">{escape(str(description))}</p>'
        if description and str(description).strip()
        else ""
    )
    price_html = _price_badge_html(place)

    links_html = (
        f'<div class="itinerary-links">{"".join(links)}</div>' if links else ""
    )
    return (
        '<div class="itinerary-place">'
        f'<div class="itinerary-place-head"><span class="itinerary-place-name">{name}'
        f"</span>{category_html}</div>"
        f"{description_html}{price_html}{meta_html}{links_html}</div>"
    )


def _format_distance(value: Any) -> str | None:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if amount < 1:
        return f"{round(amount * 1000)} m"
    return f"{amount:.1f} km".replace(".", ",")


def _day_anchor(day: Any) -> str:
    """Retourne un identifiant HTML stable pour une journée."""
    slug = str(day).strip().replace(" ", "-") or "1"
    return f"itinerary-day-{slug}"


def _day_step_count(item: dict[str, Any]) -> int:
    """Compte les étapes affichées pour une journée."""
    count = sum(1 for key in _SLOT_LABELS if isinstance(item.get(key), dict))
    count += sum(
        1 for place in (item.get("places") or []) if isinstance(place, dict)
    )
    return count


def day_nav_html(items: list[dict[str, Any]] | None) -> str:
    """Construit la barre d'accès rapide aux journées du séjour."""
    links: list[str] = []
    for index, item in enumerate(items or [], start=1):
        if not isinstance(item, dict):
            continue
        day = item.get("day") if item.get("day") is not None else index
        steps = _day_step_count(item)
        meta = f"{steps} étape{'s' if steps > 1 else ''}" if steps else "Temps libre"
        links.append(
            f'<a class="itinerary-day-link" '
            f'href="#{escape(_day_anchor(day), quote=True)}">'
            '<span class="itinerary-day-link-dot" aria-hidden="true"></span>'
            '<span class="itinerary-day-link-body">'
            f'<span class="itinerary-day-link-label">Jour {escape(str(day))}</span>'
            f'<span class="itinerary-day-link-meta">{escape(meta)}</span>'
            "</span></a>"
        )
    if not links:
        return ""
    return (
        '<nav class="itinerary-day-nav" aria-label="Accès rapide aux jours">'
        f'{"".join(links)}</nav>'
    )


def _format_duration(value: Any) -> str | None:
    try:
        minutes = float(value)
    except (TypeError, ValueError):
        return None
    if minutes < 60:
        return f"{round(minutes)} min"
    hours, remaining = divmod(round(minutes), 60)
    if remaining:
        return f"{hours} h {remaining:02d}"
    return f"{hours} h"


def _travel_html(item: dict[str, Any]) -> str:
    legs = [
        leg for leg in (item.get("travel_legs") or [])
        if isinstance(leg, dict)
    ]
    transport_items = [
        transport for transport in (item.get("transport_items") or [])
        if isinstance(transport, dict)
    ]
    if not legs and not transport_items:
        return ""
    rows: list[str] = []
    for leg in legs:
        origin = escape(str(leg.get("from_name") or "Étape"))
        destination = escape(str(leg.get("to_name") or "Étape"))
        distance = _format_distance(leg.get("distance_km"))
        duration = _format_duration(leg.get("duration_minutes"))
        stat_parts: list[str] = []
        if distance:
            stat_parts.append(
                f'<span class="itinerary-travel-stat">{lucide_icon("map", size=12)}'
                f"{escape(distance)}</span>"
            )
        if duration:
            stat_parts.append(
                f'<span class="itinerary-travel-stat">{lucide_icon("clock", size=12)}'
                f"{escape(duration)}</span>"
            )
        estimate_key = "estimated" if leg.get("is_estimate") else "calculated"
        estimate_label = "estimé" if leg.get("is_estimate") else "calculé"
        source_url = _safe_url(leg.get("source_url"))
        if source_url:
            source_label = escape(str(leg.get("source_name") or "Source"))
            source_html = (
                f' · <a href="{escape(source_url, quote=True)}" '
                f'target="_blank" rel="noopener noreferrer">{source_label}</a>'
            )
        else:
            source_html = ""
        rows.append(
            '<div class="itinerary-travel-leg">'
            '<div class="itinerary-travel-route">'
            f'<strong>{origin} <span aria-hidden="true">→</span> {destination}</strong>'
            f'<span class="itinerary-travel-kind itinerary-travel-kind-{estimate_key}">{estimate_label}</span>'
            "</div>"
            + (f'<div class="itinerary-travel-stats">{"".join(stat_parts)}</div>' if stat_parts else "")
            + (f'<div class="itinerary-travel-source">{source_html.lstrip(" ·")}</div>' if source_html else "")
            + "</div>"
        )
    transport_rows: list[str] = []
    for transport in transport_items:
        label = str(transport.get("name") or "Transport")
        retrieved_at = transport.get("price_retrieved_at")
        transport_rows.append(
            '<div class="itinerary-travel-cost-row">'
            f'<span class="itinerary-travel-cost-name">{escape(label)}</span>'
            f"{_price_badge_html(transport)}"
            + (
                f'<span class="itinerary-travel-retrieved">Tarif récupéré le {escape(str(retrieved_at))}</span>'
                if retrieved_at else ""
            )
            + "</div>"
        )
    travel_rows = "".join(rows)
    if transport_rows:
        travel_rows += (
            '<div class="itinerary-travel-costs">'
            '<strong>Coût du transport</strong>'
            + "".join(transport_rows)
            + "</div>"
        )
    return (
        '<div class="itinerary-travel">'
        '<div class="itinerary-section-title">'
        f"{lucide_icon('route', size=13)}<span>Déplacements</span></div>"
        + travel_rows
        + "</div>"
    )


def _day_card_html(item: dict[str, Any], index: int) -> str:
    """Construit la carte HTML d'une journée du programme."""
    day = item.get("day") if item.get("day") is not None else index
    places = [place for place in item.get("places") or [] if isinstance(place, dict)]

    if places:
        visits = "".join(_place_card_html(place) for place in places)
        visits_html = (
            '<div class="itinerary-section">'
            '<div class="itinerary-section-title">'
            f'{lucide_icon("map-pin", size=13)}<span>Visites</span></div>'
            f'<div class="itinerary-places">{visits}</div></div>'
        )
    else:
        visits_html = (
            '<div class="itinerary-free">Temps libre et découvertes personnelles.</div>'
        )

    slots: list[tuple[str, str, dict[str, Any], str]] = []
    for key, (label, icon_name) in _SLOT_LABELS.items():
        place = item.get(key)
        if isinstance(place, dict):
            slots.append((label, icon_name, place, _SLOT_TONES.get(key, "stay")))
    slots_html = ""
    if slots:
        slot_cards = "".join(
            f'<div class="itinerary-slot itinerary-slot--{tone}">'
            '<div class="itinerary-slot-rail" aria-hidden="true">'
            f'<span class="itinerary-slot-icon">{lucide_icon(icon_name, size=16)}</span>'
            "</div>"
            '<div class="itinerary-slot-content">'
            '<div class="itinerary-slot-label">'
            f"<span>{escape(label)}</span></div>"
            f"{_place_card_html(place)}</div></div>"
            for label, icon_name, place, tone in slots
        )
        slots_html = f'<div class="itinerary-slots">{slot_cards}</div>'

    notes = [str(note) for note in (item.get("opening_notes") or []) if str(note).strip()]
    notes_html = ""
    if notes:
        notes_html = (
            '<div class="itinerary-notes">Horaires à vérifier : '
            f"{escape(' · '.join(notes))}</div>"
        )

    travel_html = _travel_html(item)
    visit_count = len(places)
    if visit_count:
        count_label = f"{visit_count} visite{'s' if visit_count > 1 else ''}"
    elif slots:
        count_label = f"{len(slots)} étape{'s' if len(slots) > 1 else ''}"
    else:
        count_label = "0 visite"
    return (
        f'<article class="itinerary-day" id="{escape(_day_anchor(day), quote=True)}">'
        '<div class="itinerary-day-head">'
        f'<span class="itinerary-day-badge">Jour {escape(str(day))}</span>'
        f'<span class="itinerary-day-count">{count_label}</span>'
        "</div>"
        f'<div class="itinerary-day-body">{visits_html}{slots_html}'
        f"{travel_html}{notes_html}</div>"
        "</article>"
    )


def program_sources(program: dict[str, Any] | None) -> list[dict[str, str]]:
    """Retourne les sources uniques citées dans un programme."""
    if not isinstance(program, dict):
        return []
    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in program.get("items") or []:
        if not isinstance(item, dict):
            continue
        places = list(item.get("places") or [])
        for key in ("restaurant", "accommodation", "activity"):
            if isinstance(item.get(key), dict):
                places.append(item[key])
        for place in places:
            if not isinstance(place, dict):
                continue
            candidates: list[tuple[Any, Any]] = []
            if place.get("price_source_url"):
                candidates.append(
                    (
                        place.get("price_source_url"),
                        place.get("price_source_name")
                        or place.get("source_name")
                        or place.get("source")
                        or "Source du prix",
                    )
                )
            if place.get("source_url"):
                candidates.append(
                    (
                        place.get("source_url"),
                        place.get("source_name")
                        or place.get("source")
                        or "OpenStreetMap",
                    )
                )
            for url, source_name in candidates:
                if not url:
                    continue
                url = normalize_routing_url(str(url))
                if not url or url in seen:
                    continue
                seen.add(str(url))
                sources.append(
                    {
                        "name": str(source_name),
                        "url": str(url),
                        "place": str(place.get("name") or ""),
                    }
                )
        for transport_item in item.get("transport_items") or []:
            if not isinstance(transport_item, dict):
                continue
            candidates = []
            if transport_item.get("price_source_url"):
                candidates.append(
                    (
                        transport_item.get("price_source_url"),
                        transport_item.get("price_source_name")
                        or transport_item.get("source_name")
                        or "Tarif transport",
                    )
                )
            if transport_item.get("source_url"):
                candidates.append(
                    (
                        transport_item.get("source_url"),
                        transport_item.get("source_name") or "Routage",
                    )
                )
            for url, source_name in candidates:
                if not url:
                    continue
                url = normalize_routing_url(str(url))
                if not url or url in seen:
                    continue
                seen.add(str(url))
                sources.append(
                    {
                        "name": str(source_name),
                        "url": str(url),
                        "place": str(transport_item.get("name") or ""),
                    }
                )
    travel_sources = (program.get("travel_summary") or {}).get("sources") or []
    for source in travel_sources:
        if not isinstance(source, dict):
            continue
        url = source.get("url")
        if not url:
            continue
        url = normalize_routing_url(str(url))
        if not url or url in seen:
            continue
        seen.add(str(url))
        sources.append(
            {
                "name": str(source.get("name") or "Routage"),
                "url": str(url),
                "place": "Itinéraire",
            }
        )
    return sources


def render_itinerary(
    program: dict[str, Any] | None,
    *,
    show_sources: bool = True,
    source_key: str = "itinerary_sources",
) -> None:
    """Affiche le programme sous forme de cartes jour par jour."""
    if not isinstance(program, dict) or not program.get("items"):
        st.info(
            "Aucun itinéraire disponible. Lancez une planification pour "
            "générer un programme jour par jour."
        )
        return

    destination = str(program.get("destination") or "Destination")
    days = program.get("days") or len(program.get("items") or [])
    currency = str(program.get("currency") or "")

    meta_pills: list[str] = [
        f'<span class="itinerary-pill">{escape(str(days))} jour(s)</span>'
    ]
    if program.get("budget") is not None:
        try:
            budget_text = f"{float(program['budget']):,.0f}".replace(",", " ")
        except (TypeError, ValueError):
            budget_text = str(program["budget"])
        meta_pills.append(
            f'<span class="itinerary-pill">Budget {escape(budget_text)} '
            f"{escape(currency)}</span>"
        )
    travel = program.get("travel_summary") or {}
    if isinstance(travel, dict) and travel.get("leg_count"):
        distance = _format_distance(travel.get("total_distance_km"))
        duration = _format_duration(travel.get("total_duration_minutes"))
        details = " · ".join(part for part in (distance, duration) if part)
        if details:
            meta_pills.append(
                f'<span class="itinerary-pill">Déplacements : {escape(details)}</span>'
            )
    if program.get("updated_at"):
        meta_pills.append(
            '<span class="itinerary-pill itinerary-pill-muted">Mis à jour : '
            f"{escape(str(program['updated_at'])[:16])}</span>"
        )

    items = program.get("items") or []
    st.markdown(
        '<div class="itinerary-summary">'
        '<div class="itinerary-hero-main">'
        '<div class="itinerary-summary-kicker">'
        f'{lucide_icon("compass", size=13)}<span>Votre programme</span></div>'
        f'<div class="itinerary-summary-title">{escape(str(days))} jour(s) à '
        f"{escape(destination)}</div>"
        f'<div class="itinerary-summary-meta">{"".join(meta_pills)}</div>'
        "</div>"
        f"{day_nav_html(items)}"
        "</div>",
        unsafe_allow_html=True,
    )

    day_cards = "".join(
        _day_card_html(item, index)
        for index, item in enumerate(items, start=1)
        if isinstance(item, dict)
    )
    if day_cards:
        st.markdown(
            f'<div class="itinerary-days">{day_cards}</div>',
            unsafe_allow_html=True,
        )

    if show_sources:
        sources = program_sources(program)
        if sources:
            with st.expander(
                f"Sources consultées ({len(sources)})",
                key=source_key,
            ):
                for source in sources:
                    url = _safe_url(source.get("url"))
                    place = source.get("place")
                    label = escape(str(source["name"]))
                    if place:
                        label += f" — {escape(str(place))}"
                    if url:
                        st.markdown(
                            f'- [{label}]({url})',
                            unsafe_allow_html=False,
                        )
                    else:
                        st.markdown(f"- {label}")
