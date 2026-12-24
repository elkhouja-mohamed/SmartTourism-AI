"""Composants réutilisables d'affichage d'un itinéraire jour par jour."""

from __future__ import annotations

from html import escape
from typing import Any
from urllib.parse import urlparse

import streamlit as st

from frontend.components.icons import lucide_icon

_SLOT_LABELS = {
    "restaurant": ("Restauration", "utensils"),
    "accommodation": ("Hébergement", "bed-double"),
    "activity": ("Activité", "ticket"),
}


def _safe_url(value: Any) -> str | None:
    """Retourne une URL http(s) valide ou None."""
    if not isinstance(value, str):
        return None
    url = value.strip()
    if not url:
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


def _place_card_html(place: dict[str, Any]) -> str:
    """Construit la carte HTML d'un lieu d'une journée."""
    name = escape(str(place.get("name") or "Lieu sans nom"))
    category = str(place.get("category") or "").replace("_", " ").strip()
    category_html = (
        f'<span class="itinerary-category">{escape(category)}</span>'
        if category
        else ""
    )

    meta_parts: list[str] = []
    if place.get("address"):
        meta_parts.append(escape(str(place["address"])))
    if place.get("cuisine"):
        meta_parts.append(f"Cuisine : {escape(str(place['cuisine']))}")
    if place.get("opening_hours"):
        meta_parts.append(f"Horaires : {escape(str(place['opening_hours']))}")
    price = _format_price(place)
    if price:
        meta_parts.append(f"Prix : {escape(price)}")

    links: list[str] = []
    website = _safe_url(place.get("website"))
    if website:
        links.append(
            f'<a href="{escape(website, quote=True)}" target="_blank" '
            'rel="noopener noreferrer">Site web</a>'
        )
    source_url = _safe_url(place.get("source_url"))
    if source_url:
        source_name = str(
            place.get("source_name") or place.get("source") or "Voir la source"
        )
        links.append(
            f'<a href="{escape(source_url, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{escape(source_name)}</a>'
        )
    price_source_url = _safe_url(place.get("price_source_url"))
    if price_source_url and price_source_url != source_url:
        price_source_name = str(
            place.get("price_source_name") or "Source du prix"
        )
        links.append(
            f'<a href="{escape(price_source_url, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{escape(price_source_name)}</a>'
        )

    meta_html = (
        f'<div class="itinerary-meta">{" · ".join(meta_parts)}</div>'
        if meta_parts
        else ""
    )
    links_html = (
        f'<div class="itinerary-links">{"".join(links)}</div>' if links else ""
    )
    return (
        '<div class="itinerary-place">'
        f'<div class="itinerary-place-head"><span class="itinerary-place-name">{name}'
        f"</span>{category_html}</div>"
        f"{meta_html}{links_html}</div>"
    )


def _format_distance(value: Any) -> str | None:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if amount < 1:
        return f"{round(amount * 1000)} m"
    return f"{amount:.1f} km".replace(".", ",")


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
    if not legs:
        return ""
    rows: list[str] = []
    for leg in legs:
        origin = escape(str(leg.get("from_name") or "Étape"))
        destination = escape(str(leg.get("to_name") or "Étape"))
        distance = _format_distance(leg.get("distance_km"))
        duration = _format_duration(leg.get("duration_minutes"))
        details = " · ".join(part for part in (distance, duration) if part)
        estimate = "estimé" if leg.get("is_estimate") else "réel"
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
            f"{origin} → {destination}"
            + (f" : {escape(details)}" if details else "")
            + f" ({estimate}){source_html}</div>"
        )
    return (
        '<div class="itinerary-travel">'
        '<div class="itinerary-section-title">Déplacements</div>'
        + "".join(rows)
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
            '<div class="itinerary-section-title">Visites</div>'
            f'<div class="itinerary-places">{visits}</div></div>'
        )
    else:
        visits_html = (
            '<div class="itinerary-free">Temps libre et découvertes personnelles.</div>'
        )

    slots: list[tuple[str, str, dict[str, Any]]] = []
    for key, (label, icon_name) in _SLOT_LABELS.items():
        place = item.get(key)
        if isinstance(place, dict):
            slots.append((label, icon_name, place))
    slots_html = ""
    if slots:
        slot_cards = "".join(
            '<div class="itinerary-slot">'
            '<div class="itinerary-slot-label">'
            f'{lucide_icon(icon_name, size=14)} {escape(label)}</div>'
            f"{_place_card_html(place)}</div>"
            for label, icon_name, place in slots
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
    count_label = f"{visit_count} visite{'s' if visit_count > 1 else ''}"
    return (
        '<div class="itinerary-day">'
        '<div class="itinerary-day-head">'
        f'<span class="itinerary-day-badge">Jour {escape(str(day))}</span>'
        f'<span class="itinerary-day-count">{count_label}</span>'
        "</div>"
        f'<div class="itinerary-day-body">{visits_html}{slots_html}'
        f"{travel_html}{notes_html}</div>"
        "</div>"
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

    st.markdown(
        '<div class="itinerary-summary">'
        f'<div class="itinerary-summary-title">{escape(str(days))} jour(s) à '
        f"{escape(destination)}</div>"
        f'<div class="itinerary-summary-meta">{"".join(meta_pills)}</div>'
        "</div>",
        unsafe_allow_html=True,
    )

    for index, item in enumerate(program.get("items") or [], start=1):
        if not isinstance(item, dict):
            continue
        st.markdown(_day_card_html(item, index), unsafe_allow_html=True)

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
