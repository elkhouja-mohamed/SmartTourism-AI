"""Vue de conversation moderne entre l'utilisateur et l'agent IA."""

import re
from collections.abc import Callable
from html import escape
from typing import Any
from urllib.parse import quote, urlparse

import streamlit as st

from frontend import api_client
from frontend.components.budget_view import render_budget_summary
from frontend.components.copy_button import copy_button
from frontend.components.feedback import render_api_error
from frontend.components.icons import asset_path, lucide_icon
from frontend.components.itinerary import render_itinerary
from frontend.components.map_view import render_map
from frontend.components.response_formatter import render_response_html
from tools.routing import normalize_routing_url

SUGGESTIONS: dict[str, str] = {
    "Que visiter à Marrakech ?": "Que visiter à Marrakech ?",
    "Planifie 3 jours à Paris": "Planifie 3 jours à Paris, que visiter et où manger ?",
    "Où manger à Lyon ?": "Où manger à Lyon ?",
    "Budget pour 5 jours à Rome ?": "Combien coûte un séjour de 5 jours à Rome ?",
}

_SOURCES_HEADING = re.compile(r"^[ \t]*Sources[ \t]*:[ \t]*\n", re.IGNORECASE | re.MULTILINE)
_SOURCES_LINK = re.compile(
    r"^\s*[-*]\s*\[(?P<label>[^\]]+)\]\((?P<url>https?://[^)\s]+)\)\s*$"
)


def _safe_url(value: Any) -> str | None:
    """Retourne une URL http(s) valide ou None (protection contre les liens dangereux)."""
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


def _split_inline_sources(content: str) -> tuple[str, list[dict[str, str]]]:
    """Sépare le corps de la réponse du bloc « Sources : » ajouté par l'agent.

    Le bloc n'est retiré que s'il se trouve en fin de réponse et qu'il ne
    contient que des liens Markdown, afin de ne jamais tronquer une réponse
    légitime de l'agent.
    """
    text = content or ""
    matches = list(_SOURCES_HEADING.finditer(text))
    if not matches:
        return text.strip(), []

    heading = matches[-1]
    links: list[dict[str, str]] = []
    for raw_line in text[heading.end() :].splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _SOURCES_LINK.match(line)
        if match is None:
            return text.strip(), []
        links.append(
            {
                "label": match.group("label").strip(),
                "url": match.group("url").strip(),
            }
        )
    if not links:
        return text.strip(), []
    return text[: heading.start()].rstrip(), links


def _collect_sources(
    details: dict[str, Any],
    inline_links: list[dict[str, str]],
) -> list[dict[str, Any]]:
    """Fusionne les lieux structurés et les liens de source sans doublon."""
    sources: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    places = details.get("places") or []
    if isinstance(places, list):
        for place in places:
            if not isinstance(place, dict):
                continue
            source_url = _safe_url(place.get("source_url"))
            if source_url:
                seen_urls.add(source_url)
            website = _safe_url(place.get("website"))
            if website:
                seen_urls.add(website)
            sources.append(dict(place))

    for link in inline_links:
        url = _safe_url(link.get("url"))
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        sources.append(
            {
                "name": link.get("label") or "Source",
                "url": url,
                "external": True,
            }
        )
    return sources


def _place_price_label(place: dict[str, Any]) -> tuple[str, str]:
    """Retourne un prix et un statut d'affichage sans estimer de valeur."""
    price = place.get("price")
    if price in (None, ""):
        return "Prix non communiqué par la source", "unavailable"
    value = str(price).strip()
    currency = str(place.get("price_currency") or "").strip()
    if currency and currency.lower() not in value.lower():
        value = f"{value} {currency}"
    reliability = str(place.get("price_reliability") or "").lower()
    if reliability in {"official", "official_website"}:
        return value, "confirmed"
    if reliability == "free_mode":
        return value, "confirmed"
    return value, "estimated"


def _place_card_html(place: dict[str, Any]) -> str:
    """Construit une carte de lieu, en conservant seulement les données reçues."""
    name = escape(str(place.get("name") or "Lieu sans nom"))
    category = str(place.get("category") or "").replace("_", " ").strip()
    category_html = (
        f'<span class="chat-place-category">{escape(category)}</span>'
        if category else ""
    )
    address = place.get("address") or place.get("city")
    address_html = (
        '<div class="chat-place-address">'
        f'{lucide_icon("map-pin", size=14)}<span>{escape(str(address))}</span></div>'
        if address else ""
    )
    image_url = next(
        (_safe_url(place.get(key)) for key in ("image_url", "image", "photo_url", "thumbnail")
         if _safe_url(place.get(key))),
        None,
    )
    image_html = (
        f'<img class="chat-place-image" src="{escape(image_url, quote=True)}" '
        f'alt="Photo de {name}" loading="lazy">'
        if image_url else '<div class="chat-place-image chat-place-image-empty" aria-hidden="true">'
        f'{lucide_icon("map-pin", size=24)}</div>'
    )
    price, status = _place_price_label(place)
    price_caption = "Prix par nuit" if any(
        token in str(place.get("category") or "").lower()
        for token in ("hotel", "hébergement", "hebergement", "hostel", "guest")
    ) else "Prix indiqué"
    price_html = (
        '<div class="chat-place-price">'
        f'<span class="chat-place-price-caption">{price_caption}</span>'
        f'<strong>{escape(price)}</strong>'
        f'<span class="chat-place-status chat-place-status-{status}">'
        f'{"Confirmé" if status == "confirmed" else "Estimé" if status == "estimated" else "Indisponible"}'
        '</span></div>'
    )
    availability = place.get("availability")
    availability_html = (
        '<div class="chat-place-detail"><span>Disponibilité</span>'
        f'<strong>{escape(str(availability))}</strong></div>'
        if availability else ""
    )
    coordinates = ""
    latitude, longitude = place.get("latitude"), place.get("longitude")
    if (
        isinstance(latitude, (int, float)) and not isinstance(latitude, bool)
        and isinstance(longitude, (int, float)) and not isinstance(longitude, bool)
    ):
        coordinates = (
            f"{float(latitude):.5f}, {float(longitude):.5f}"
        )
    coordinates_html = (
        '<div class="chat-place-detail"><span>Coordonnées GPS</span>'
        f'<strong>{escape(coordinates)}</strong></div>'
        if coordinates else ""
    )
    extra_rows: list[str] = []
    for label, key in (("Cuisine", "cuisine"), ("Horaires", "opening_hours")):
        if place.get(key):
            extra_rows.append(
                '<div class="chat-place-detail"><span>'
                f'{label}</span><strong>{escape(str(place[key]))}</strong></div>'
            )
    map_url = None
    if coordinates:
        map_url = (
            f"https://www.openstreetmap.org/?mlat={float(latitude):.5f}"
            f"&mlon={float(longitude):.5f}#map=16/{float(latitude):.5f}/"
            f"{float(longitude):.5f}"
        )
    elif address:
        map_url = f"https://www.google.com/maps/search/?api=1&query={quote(str(address), safe='')}"
    actions: list[str] = []
    if map_url:
        actions.append(
            f'<a class="chat-place-action chat-place-action-primary" '
            f'href="{escape(map_url, quote=True)}" target="_blank" '
            'rel="noopener noreferrer">'
            f'{lucide_icon("map", size=14)}<span>Voir sur la carte</span></a>'
        )
    for key, label in (("website", "Site web"),
                       ("source_url", place.get("source_name") or "Source"),
                       ("price_source_url", place.get("price_source_name") or "Source du prix")):
        url = _safe_url(place.get(key))
        if url and all(url not in action for action in actions):
            actions.append(
                f'<a class="chat-place-action" href="{escape(url, quote=True)}" '
                f'target="_blank" rel="noopener noreferrer">'
                f'{lucide_icon("external-link", size=13)}<span>{escape(str(label))}</span></a>'
            )
    details_html = availability_html + coordinates_html + "".join(extra_rows)
    actions_html = f'<div class="chat-place-actions">{"".join(actions)}</div>' if actions else ""
    return (
        '<article class="chat-place-card">'
        f'<div class="chat-place-media">{image_html}</div>'
        '<div class="chat-place-content">'
        f'<div class="chat-place-heading"><h4>{name}</h4>{category_html}</div>'
        f'{address_html}{price_html}'
        f'<div class="chat-place-details">{details_html}</div>'
        f'{actions_html}</div></article>'
    )


def _render_place_cards(places: list[Any]) -> None:
    """Affiche les lieux structurés en grille responsive."""
    cards = [
        _place_card_html(place)
        for place in places
        if isinstance(place, dict)
    ]
    if cards:
        st.markdown(
            '<div class="chat-place-grid">' + "".join(cards) + "</div>",
            unsafe_allow_html=True,
        )


def _without_card_repetitions(content: str, places: list[Any]) -> str:
    """Retire du texte les lignes de liste déjà reprises dans les cartes."""
    names = {
        str(place.get("name") or "").strip().casefold()
        for place in places if isinstance(place, dict) and place.get("name")
    }
    if not names:
        return content
    kept: list[str] = []
    suppress_card_details = False
    for line in content.splitlines():
        stripped = line.strip()
        candidate = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", stripped).casefold()
        numbered_item = re.match(r"^\s*\d+[.)]\s+", stripped) is not None
        bullet_detail = re.match(r"^\s*[-*•]\s+", stripped) is not None
        if numbered_item and suppress_card_details:
            suppress_card_details = False
        elif suppress_card_details and (not stripped or bullet_detail):
            continue
        elif suppress_card_details:
            suppress_card_details = False
        if candidate and any(name in candidate for name in names):
            suppress_card_details = True
            continue
        if suppress_card_details:
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def _has_details(details: dict[str, Any]) -> bool:
    """Indique si le message contient des entités ou des étapes à afficher."""
    if not isinstance(details, dict) or not details:
        return False
    steps = [step for step in (details.get("steps") or []) if str(step).strip()]
    entities = details.get("entities")
    has_entities = isinstance(entities, dict) and bool(entities)
    return bool(steps or has_entities)


def _render_assistant_header() -> None:
    """Affiche un en-tête clair pour une réponse de l'agent."""
    st.markdown(
        '<div class="agent-response-header">'
        '<span class="agent-chip agent-chip-brand">'
        f'{lucide_icon("sparkles", size=13)}Assistant IA</span>'
        '<span class="agent-response-label">Réponse</span>'
        "</div>",
        unsafe_allow_html=True,
    )


def _source_card_html(index: int, source: dict[str, Any]) -> str:
    """Construit la carte HTML d'une source (lieu ou lien externe)."""
    if source.get("external"):
        url = _safe_url(source.get("url"))
        label = escape(str(source.get("name") or "Source"))
        title = (
            f'<a href="{escape(url, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{label}</a>'
            if url
            else label
        )
        return (
            f'<div class="source-card"><span class="source-index">{index}</span>'
            f'<div class="source-body"><div class="source-title">{title}</div>'
            '<div class="source-meta">Lien source fourni avec la réponse</div>'
            "</div></div>"
        )

    name = escape(str(source.get("name") or "Lieu sans nom"))
    category = str(source.get("category") or "lieu").replace("_", " ").strip()
    category_html = (
        f'<span class="source-category">{escape(category)}</span>' if category else ""
    )

    meta_parts: list[str] = []
    for key in ("city", "address"):
        value = source.get(key)
        if value:
            meta_parts.append(escape(str(value)))
    if source.get("cuisine"):
        meta_parts.append(f"Cuisine : {escape(str(source['cuisine']))}")
    if source.get("opening_hours"):
        meta_parts.append(f"Horaires : {escape(str(source['opening_hours']))}")
    if source.get("price"):
        price = str(source["price"])
        currency = source.get("price_currency")
        if currency and currency not in price:
            price = f"{price} {currency}"
        meta_parts.append(f"Prix : {escape(price)}")
    if source.get("availability"):
        meta_parts.append(
            f"Disponibilité : {escape(str(source['availability']))}"
        )

    links: list[str] = []
    website = _safe_url(source.get("website"))
    if website:
        links.append(
            f'<a href="{escape(website, quote=True)}" target="_blank" '
            'rel="noopener noreferrer">Site web</a>'
        )
    source_url = _safe_url(source.get("source_url"))
    if source_url:
        source_name = escape(
            str(source.get("source_name") or source.get("source") or "Voir la source")
        )
        links.append(
            f'<a href="{escape(source_url, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{source_name}</a>'
        )
    latitude = source.get("latitude")
    longitude = source.get("longitude")
    if (
        isinstance(latitude, (int, float))
        and isinstance(longitude, (int, float))
        and not isinstance(latitude, bool)
        and not isinstance(longitude, bool)
    ):
        map_url = (
            f"https://www.openstreetmap.org/?mlat={float(latitude):.5f}"
            f"&mlon={float(longitude):.5f}#map=17/{float(latitude):.5f}/"
            f"{float(longitude):.5f}"
        )
        links.append(
            f'<a href="{escape(map_url, quote=True)}" target="_blank" '
            'rel="noopener noreferrer">Carte</a>'
        )

    meta_html = (
        f'<div class="source-meta">{" · ".join(meta_parts)}</div>'
        if meta_parts
        else ""
    )
    links_html = (
        f'<div class="source-links">{"".join(links)}</div>' if links else ""
    )
    return (
        f'<div class="source-card"><span class="source-index">{index}</span>'
        f'<div class="source-body"><div class="source-title">{name}'
        f"{category_html}</div>{meta_html}{links_html}</div></div>"
    )


def _render_sources_popover(sources: list[dict[str, Any]], *, key: str) -> None:
    """Affiche les sources dans un cadre interactif masqué par défaut."""
    with st.popover(
        f"Sources ({len(sources)})",
        key=key,
        width="content",
    ):
        st.markdown(
            '<div class="sources-panel-title">Sources consultées</div>',
            unsafe_allow_html=True,
        )
        for index, source in enumerate(sources, start=1):
            st.markdown(
                _source_card_html(index, source),
                unsafe_allow_html=True,
            )


def _render_details_popover(details: dict[str, Any], *, key: str) -> None:
    """Affiche les entités et étapes de l'agent dans un cadre masqué par défaut."""
    entities = details.get("entities")
    entities = entities if isinstance(entities, dict) else {}
    steps = [
        str(step) for step in (details.get("steps") or []) if str(step).strip()
    ]

    with st.popover(
        "Détails",
        key=key,
        width="content",
    ):
        entity_chips: list[str] = []
        if entities.get("destination"):
            entity_chips.append(f"Destination : {entities['destination']}")
        if entities.get("duration_days"):
            entity_chips.append(f"Durée : {entities['duration_days']} jour(s)")
        if entities.get("budget") is not None:
            currency = entities.get("currency") or ""
            budget_text = f"{entities['budget']} {currency}".strip()
            entity_chips.append(f"Budget : {budget_text}")
        for interest in entities.get("interests") or []:
            entity_chips.append(f"Centre d'intérêt : {interest}")
        for constraint in entities.get("constraints") or []:
            entity_chips.append(f"Contrainte : {constraint}")

        entities_html = ""
        if entity_chips:
            chips = "".join(
                f'<span class="detail-chip">{escape(str(chip))}</span>'
                for chip in entity_chips
            )
            entities_html = f'<div class="detail-entities">{chips}</div>'

        steps_html = ""
        if steps:
            items = "".join(f"<li>{escape(step)}</li>" for step in steps)
            steps_html = (
                '<div class="detail-subtitle">Étapes de l\'agent</div>'
                f'<ol class="details-steps">{items}</ol>'
            )

        st.markdown(
            f'<div class="details-panel">{entities_html}{steps_html}</div>',
            unsafe_allow_html=True,
        )


def _render_structured_extras(
    details: dict[str, Any],
    *,
    key: str,
    include_program: bool = True,
    include_budget: bool = True,
    include_places_map: bool = True,
) -> None:
    """Affiche carte, itinéraire et budget lorsqu'ils sont présents."""
    places = details.get("places") or []
    program = details.get("program")
    budget_report = details.get("budget_report")
    has_geodata = any(
        isinstance(place, dict)
        and place.get("latitude") is not None
        and place.get("longitude") is not None
        for place in places
    )
    if (include_program and isinstance(program, dict)) or (
        include_places_map and has_geodata
    ):
        with st.expander(
            "Carte interactive",
            key=f"chat_map_expander_{key}",
        ):
            render_map(
                places if isinstance(places, list) else [],
                program
                if include_program and isinstance(program, dict)
                else None,
                key=f"chat_map_{key}",
                height=380,
            )
    if include_program and isinstance(program, dict) and program.get("items"):
        with st.expander(
            "Itinéraire jour par jour",
            key=f"chat_itinerary_expander_{key}",
        ):
            render_itinerary(
                program,
                source_key=f"chat_itinerary_sources_{key}",
            )
    if include_budget and isinstance(budget_report, dict) and budget_report:
        with st.expander(
            "Budget du séjour",
            key=f"chat_budget_expander_{key}",
        ):
            render_budget_summary(
                budget_report,
                detail_key=f"chat_budget_detail_{key}",
            )


def _open_plan_from_message(details: dict[str, Any]) -> None:
    """Ouvre dans Planification le programme attaché au message courant."""
    program = details.get("program")
    if not isinstance(program, dict):
        return
    entities = details.get("entities")
    entities = entities if isinstance(entities, dict) else {}
    destination = program.get("destination") or entities.get("destination")
    st.session_state["last_plan"] = {
        "conversation_id": st.session_state.get("conversation_id"),
        "title": f"Itinéraire à {destination}" if destination else "Itinéraire",
        "program": program,
        "budget_report": details.get("budget_report"),
        "budget_validation": details.get("budget_validation"),
        "budget_alternatives": details.get("budget_alternatives"),
        "places": details.get("places") or [],
        "steps": details.get("steps") or [],
        "response": "",
        "entities": entities,
    }
    st.session_state["pending_nav"] = "planning"
    st.rerun()


def _render_message(
    message: dict[str, Any],
    *,
    index: int = 0,
    show_place_cards: bool = True,
    show_structured_extras: bool = True,
) -> None:
    """Affiche un message utilisateur ou assistant dans une bulle dédiée."""
    role = str(message.get("role") or "assistant")
    content = str(message.get("content") or "")

    if role == "user":
        with st.chat_message("user", avatar=asset_path("avatar-user.svg")):
            st.markdown(content)
        return

    with st.chat_message("assistant", avatar=asset_path("avatar-assistant.svg")):
        raw_details = message.get("details")
        details = raw_details if isinstance(raw_details, dict) else {}
        body, inline_sources = _split_inline_sources(content)
        places = details.get("places") or []
        intent = str(details.get("intent") or "")
        program = details.get("program")
        has_saved_program = (
            isinstance(program, dict) and bool(program.get("items"))
        )
        is_trip_planning_result = (
            has_saved_program and intent == "trip_planning"
        )
        place_search = intent in {
            "tourism_search",
            "restaurants",
            "accommodations",
            "activities",
        }
        display_place_cards = show_place_cards and (
            not has_saved_program or place_search
        )
        if display_place_cards and isinstance(places, list) and places:
            body = _without_card_repetitions(body, places)
        sources = _collect_sources(details, inline_sources)
        message_id = message.get("id")
        message_key = str(message_id if message_id is not None else f"idx{index}")

        _render_assistant_header()
        if body.strip():
            st.markdown(
                f'<div class="resp-content">{render_response_html(body)}</div>',
                unsafe_allow_html=True,
            )
        if display_place_cards and isinstance(places, list) and places:
            _render_place_cards(places)
        elif not content.strip():
            st.warning("La réponse de l'agent est vide.")

        show_actions = bool(sources or _has_details(details) or body.strip())
        if show_actions:
            with st.container(
                horizontal=True,
                vertical_alignment="center",
                gap="small",
                key=f"message_actions_{message_key}",
            ):
                if sources:
                    _render_sources_popover(sources, key=f"sources_{message_key}")
                if _has_details(details):
                    _render_details_popover(details, key=f"details_{message_key}")
                if body.strip():
                    copy_button(body, key=f"copy_message_{message_key}")
        if show_structured_extras and not is_trip_planning_result:
            _render_structured_extras(
                details,
                key=message_key,
                include_program=not has_saved_program,
                include_budget=not has_saved_program or intent == "budget",
                include_places_map=not has_saved_program or place_search,
            )
        if is_trip_planning_result and show_structured_extras:
            with st.container(
                border=True,
                key=f"plan_handoff_{message_key}",
            ):
                st.markdown(
                    '<div class="assistant-plan-handoff">'
                    f'<span class="assistant-plan-handoff-icon">'
                    f'{lucide_icon("route", size=18)}</span>'
                    '<div><strong>Programme complet dans Planification</strong>'
                    '<span>Itinéraire, carte et budget regroupés au même endroit.</span>'
                    '</div></div>',
                    unsafe_allow_html=True,
                )
                if st.button(
                    "Ouvrir Planification",
                    key=f"open_plan_{message_key}",
                    type="secondary",
                    icon=":material/arrow_forward:",
                ):
                    _open_plan_from_message(details)


def _render_welcome() -> None:
    """Affiche le message d'accueil et les suggestions de questions."""
    with st.container(border=True, key="chat_welcome"):
        st.markdown(
            '<div class="assistant-welcome-layout">'
            '<div class="assistant-welcome-copy">'
            '<div class="assistant-welcome-kicker">'
            f'{lucide_icon("sparkles", size=14)}<span>Votre compagnon de voyage</span></div>'
            '<h2>Votre prochain voyage commence ici.</h2>'
            '<p>Découvrez des lieux, imaginez un itinéraire ou préparez votre budget. '
            'Posez votre question simplement : je vous accompagne étape par étape.</p>'
            '<div class="assistant-welcome-tags">'
            '<span>Destinations</span><span>Itinéraires</span><span>Budgets</span>'
            '</div></div>'
            '<div class="assistant-welcome-art" aria-hidden="true">'
            f'<span class="assistant-welcome-orbit">{lucide_icon("compass", size=50)}</span>'
            f'<span class="assistant-welcome-spark assistant-welcome-spark-one">{lucide_icon("sparkles", size=16)}</span>'
            f'<span class="assistant-welcome-spark assistant-welcome-spark-two">{lucide_icon("map-pin", size=17)}</span>'
            '</div></div>',
            unsafe_allow_html=True,
        )

    suggestion_key = "suggestion_choice"
    if suggestion_key not in st.session_state:
        st.session_state[suggestion_key] = None

    def _on_suggestion_change() -> None:
        selected = st.session_state.get(suggestion_key)
        if selected:
            st.session_state["pending_prompt"] = SUGGESTIONS.get(selected, selected)
            st.session_state[suggestion_key] = None

    with st.container(key="chat_suggestions"):
        st.markdown(
            '<div class="assistant-suggestions-heading">'
            f'{lucide_icon("lightbulb", size=15)}'
            '<span>Quelques idées pour commencer</span></div>',
            unsafe_allow_html=True,
        )
        st.pills(
            "Exemples de questions touristiques",
            options=list(SUGGESTIONS),
            key=suggestion_key,
            label_visibility="collapsed",
            width="stretch",
            wrap=True,
            on_change=_on_suggestion_change,
        )


def _send_prompt(
    token: str,
    prompt: str,
    conversation_id: int | None,
    on_session_expired: Callable[[], None],
) -> None:
    """Envoie le message à l'agent, affiche l'indicateur de réflexion et gère les erreurs."""
    with st.chat_message("user", avatar=asset_path("avatar-user.svg")):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar=asset_path("avatar-assistant.svg")):
        created_new = False
        with st.status(
            ":shimmer[L'agent réfléchit…]",
            type="compact",
            expanded=False,
        ) as status:
            try:
                if conversation_id is None:
                    created = api_client.create_conversation(token)
                    conversation_id = int(created["id"])
                    created_new = True
                    st.session_state["conversation_id"] = conversation_id
                result = api_client.send_conversation_message(
                    token,
                    conversation_id,
                    prompt,
                )
            except api_client.ApiError as exc:
                if exc.status_code == 401:
                    on_session_expired()
                    return
                if created_new and conversation_id is not None:
                    try:
                        api_client.delete_conversation(token, conversation_id)
                    except api_client.ApiError:
                        pass
                    st.session_state["conversation_id"] = None
                status.update(label="Réponse indisponible", state="error")
                render_api_error(
                    exc, prefix="Impossible d'obtenir une réponse : "
                )
                st.session_state["retry_prompt"] = prompt
                return
            except Exception as exc:  # noqa: BLE001 - message lisible pour l'utilisateur
                if created_new and conversation_id is not None:
                    try:
                        api_client.delete_conversation(token, conversation_id)
                    except api_client.ApiError:
                        pass
                    st.session_state["conversation_id"] = None
                status.update(label="Réponse indisponible", state="error")
                st.error(f"Erreur inattendue : {exc}")
                st.session_state["retry_prompt"] = prompt
                return

            assistant_message = (result or {}).get("assistant_message") or {}
            response_text = str(assistant_message.get("content") or "").strip()
            if not response_text:
                status.update(label="Réponse vide", state="error")
                st.warning(
                    "L'agent n'a renvoyé aucune réponse. Veuillez reformuler "
                    "votre demande ou réessayer."
                )
                st.session_state["retry_prompt"] = prompt
                return
            status.update(label="Réponse prête", state="complete")

    st.rerun()


def _render_retry_button() -> None:
    """Affiche un bouton pour relancer le dernier message en échec."""
    retry_prompt = st.session_state.get("retry_prompt")
    if not retry_prompt:
        return

    def _retry() -> None:
        st.session_state["pending_prompt"] = st.session_state.pop("retry_prompt", None)

    st.button(
        "Réessayer",
        key="retry_message_button",
        on_click=_retry,
    )


def render_agent_chat(
    token: str,
    on_session_expired: Callable[[], None],
) -> None:
    """Affiche la conversation active, l'accueil et la zone de saisie."""
    conversation_id = st.session_state.get("conversation_id")
    conversation: dict[str, Any] | None = None
    messages: list[dict[str, Any]] = []

    if conversation_id is not None:
        try:
            conversation = api_client.get_conversation(token, conversation_id)
        except api_client.ApiError as exc:
            if exc.status_code == 401:
                on_session_expired()
                return
            if exc.status_code == 404:
                st.session_state["conversation_id"] = None
                st.session_state["conversation_notice"] = (
                    "Cette conversation n'existe plus."
                )
                st.rerun()
            render_api_error(exc)
            return
        messages = list((conversation or {}).get("messages") or [])

    notice = st.session_state.pop("conversation_notice", None)
    if notice:
        st.info(notice)

    if conversation:
        title = str(conversation.get("title") or "Conversation")
        st.markdown(
            f'<h3 class="section-heading">{lucide_icon("message-square-text", size=20)}'
            f"<span>{escape(title)}</span></h3>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<h2 class="page-heading">{lucide_icon("message-circle", size=24)}'
            "<span>Assistant de voyage</span></h2>",
            unsafe_allow_html=True,
        )

    pending_prompt = st.session_state.pop("pending_prompt", None)
    if messages:
        with st.container(key="chat_thread"):
            for index, message in enumerate(messages):
                _render_message(message, index=index)
    else:
        _render_welcome()

    typed_prompt = st.chat_input(
        "Écrivez votre message...",
        key=f"chat_input_{conversation_id or 'new'}",
        max_chars=4000,
        submit_mode="disable",
    )
    prompt = typed_prompt or pending_prompt
    if prompt:
        st.session_state.pop("retry_prompt", None)
        cleaned = str(prompt).strip()
        if not cleaned:
            st.warning("Veuillez saisir un message.")
        else:
            _send_prompt(
                token,
                cleaned,
                conversation_id,
                on_session_expired,
            )

    _render_retry_button()
