"""Mise en forme structurée et lisible des réponses de l'agent.

Le texte brut renvoyé par l'agent (repli sans LLM ou réponse Markdown) est
converti en blocs HTML sémantiques : titres, sous-titres, paragraphes, listes
à puces ou numérotées et cartes « Jour N » pour les programmes de séjour.
Tout contenu dynamique est échappé avant insertion dans le HTML.
"""

from __future__ import annotations

import re
from html import escape, unescape
from typing import Any
from urllib.parse import quote, urlparse

from frontend.components.icons import lucide_icon

_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")
_CODE_RE = re.compile(r"`([^`]+)`")
_MARKDOWN_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")
_BULLET_RE = re.compile(r"^[ \t]*[•\-\*–—]\s+(.+)$")
_NUMBERED_RE = re.compile(r"^[ \t]*(\d+)[.)]\s+(.+)$")
_DAY_RE = re.compile(r"^Jour\s+(\d+)\s*:\s*(.+)$", re.IGNORECASE)
_DAY_SEGMENT_RE = re.compile(r"^(?P<key>[^:]{2,30})\s*:\s*(?P<value>.+)$")
_BULLET_LABEL_RE = re.compile(r"^(?P<label>[^:]{2,70}?)\s*:\s*(?P<value>.+)$")
_DIVIDER_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_HAS_LETTER_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")
_PRICE_RE = re.compile(r"(?<![\w])(?:\d[\d\s.,]*\s?(?:MAD|EUR|USD|DH|€|\$))(?!\w)", re.IGNORECASE)
_NOTICE_RE = re.compile(
    r"^(?P<label>à noter|attention|avertissement|important|conseil|note|"
    r"ملاحظة|تنبيه|estimation(?: indicative)?|budget(?: estimatif| indicatif)?)"
    r"\s*:\s*(?P<body>.+)$",
    re.IGNORECASE,
)

_TITLE_PREFIXES = ("programme indicatif", "estimation budgétaire")
_LEAD_PREFIXES = ("voici", "je ", "vous ", "n'hésitez")

_DAY_LABELS: dict[str, str] = {
    "lieux": "Lieux",
    "lieu": "Lieu",
    "restaurant": "Restaurant",
    "restaurants": "Restaurants",
    "hébergement": "Hébergement",
    "hebergement": "Hébergement",
    "activité": "Activité",
    "activite": "Activité",
    "activités": "Activités",
    "activites": "Activités",
}


def _safe_url(value: str) -> str | None:
    """Retourne l'URL si elle est http(s), sinon None."""
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return value


def _normalize_markdown_emphasis(text: str) -> str:
    """Répare les marqueurs gras irréguliers émis par certains modèles."""
    normalized = re.sub(r"\*{3,}", "**", text)
    return re.sub(
        r"\*\*(?P<label>[^*\n]+)\*\*\s*:\s*\*\*\s*(?=\S)",
        r"**\g<label>** : ",
        normalized,
    )


def _format_inline(text: str) -> str:
    """Échappe le HTML puis applique un formatage Markdown minimal et sûr."""
    # Les réponses générées contiennent parfois des séquences comme
    # ``****Catégorie** : ** Hôtel``. Ramener les balises étoilées à une
    # paire cohérente évite d'afficher les astérisques littéralement.
    normalized = _normalize_markdown_emphasis(text)
    escaped = escape(normalized)

    def _replace_link(match: re.Match[str]) -> str:
        label = match.group(1)
        raw_url = unescape(match.group(2))
        safe_url = _safe_url(raw_url)
        if safe_url is None:
            return label
        return (
            f'<a href="{escape(safe_url, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{label}</a>'
        )

    escaped = _LINK_RE.sub(_replace_link, escaped)
    escaped = _CODE_RE.sub(r"<code>\1</code>", escaped)
    escaped = _BOLD_RE.sub(
        lambda match: f"<strong>{match.group(1) or match.group(2)}</strong>",
        escaped,
    )
    escaped = _ITALIC_RE.sub(r"<em>\1</em>", escaped)
    escaped = _PRICE_RE.sub(r'<strong class="resp-price">\g<0></strong>', escaped)
    return escaped


def _render_notice(match: re.Match[str]) -> str:
    """Met en évidence une note sémantique sans modifier son contenu."""
    label = match.group("label").strip()
    lowered = label.lower()
    kind = "warning" if lowered in ("attention", "avertissement") else (
        "estimate" if lowered.startswith(("estimation", "budget")) else "info"
    )
    return (
        f'<aside class="resp-notice resp-notice-{kind}" role="note">'
        f'<strong>{_format_inline(label)}</strong>'
        f'<span>{_format_inline(match.group("body"))}</span></aside>'
    )


def _format_bullet_item(text: str) -> str:
    """Met en valeur le libellé d'un élément « Libellé : valeur »."""
    text = _normalize_markdown_emphasis(text)
    match = _BULLET_LABEL_RE.match(text)
    if match and _HAS_LETTER_RE.search(match.group("label")):
        label = match.group("label").strip()
        if len(label) >= 4 and label.startswith("**") and label.endswith("**"):
            label = label[2:-2].strip()
        value = match.group("value").strip()
        return (
            f'<strong class="resp-bullet-label">{_format_inline(label)}</strong>'
            f" : {_format_inline(value)}"
        )
    return _format_inline(text)


def _render_day_card(day_number: str, body: str) -> str:
    """Construit la carte structurée d'une journée du programme."""
    segments = [segment.strip() for segment in body.split("|") if segment.strip()]
    items_html: list[str] = []
    for segment in segments:
        match = _DAY_SEGMENT_RE.match(segment)
        if match:
            raw_key = match.group("key").strip()
            key_lower = raw_key.lower()
            label = _DAY_LABELS.get(key_lower, raw_key.capitalize())
            value = match.group("value").strip()
            if key_lower in ("lieux", "lieu"):
                places = [place.strip() for place in value.split(",") if place.strip()]
                if len(places) > 1:
                    value_html = "".join(
                        f'<span class="resp-place">{_format_inline(place)}</span>'
                        for place in places
                    )
                else:
                    value_html = _format_inline(value)
            else:
                value_html = _format_inline(value)
            items_html.append(
                '<li class="resp-day-item">'
                f'<span class="resp-label">{escape(label)}</span>'
                f'<span class="resp-value">{value_html}</span>'
                "</li>"
            )
        else:
            items_html.append(
                '<li class="resp-day-item">'
                f'<span class="resp-value">{_format_inline(segment)}</span>'
                "</li>"
            )
    return (
        '<div class="resp-day-card">'
        '<div class="resp-day-header">'
        f'<span class="resp-day-badge">Jour {escape(day_number)}</span>'
        "</div>"
        f'<ul class="resp-day-items">{"".join(items_html)}</ul>'
        "</div>"
    )


def _is_subtitle(line: str) -> bool:
    """Détecte un court sous-titre terminé par deux-points."""
    if not line.endswith(":") or len(line) > 60:
        return False
    lowered = line.lower()
    return not lowered.startswith(_LEAD_PREFIXES)


def render_response_html(text: str) -> str:
    """Transforme le corps d'une réponse en HTML structuré et échappé."""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    plan = _extract_text_plan(raw)
    if plan is not None:
        return _render_text_plan(plan, raw)
    return _render_standard_html(raw)


def _render_standard_html(text: str) -> str:
    """Rendu historique : titres, paragraphes, listes et cartes « Jour N »."""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    blocks: list[str] = []
    paragraph: list[str] = []
    list_items: list[str] = []
    list_ordered = False
    days: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            content = " ".join(line for line in paragraph if line)
            if content:
                blocks.append(
                    f'<p class="resp-paragraph">{_format_inline(content)}</p>'
                )
            paragraph.clear()

    def flush_list() -> None:
        nonlocal list_items, list_ordered
        if list_items:
            tag = "ol" if list_ordered else "ul"
            class_name = (
                "resp-list resp-list-numbered"
                if list_ordered
                else "resp-list"
            )
            items = "".join(f"<li>{item}</li>" for item in list_items)
            blocks.append(f'<{tag} class="{class_name}">{items}</{tag}>')
            list_items = []
            list_ordered = False

    def flush_days() -> None:
        if days:
            blocks.append(
                f'<div class="resp-days">{"".join(days)}</div>'
            )
            days.clear()

    def flush_all() -> None:
        flush_paragraph()
        flush_list()
        flush_days()

    for line in raw.split("\n"):
        stripped = line.strip()
        if not stripped:
            flush_all()
            continue

        notice_match = _NOTICE_RE.match(stripped)
        if notice_match:
            flush_all()
            blocks.append(_render_notice(notice_match))
            continue

        heading_match = _MARKDOWN_HEADING_RE.match(stripped)
        if heading_match:
            flush_all()
            blocks.append(
                f'<h4 class="resp-title">{_format_inline(heading_match.group(1))}</h4>'
            )
            continue

        if _DIVIDER_RE.match(stripped):
            flush_all()
            blocks.append('<hr class="resp-divider">')
            continue

        day_match = _DAY_RE.match(stripped)
        if day_match:
            flush_paragraph()
            flush_list()
            days.append(_render_day_card(day_match.group(1), day_match.group(2)))
            continue

        lowered = stripped.lower()
        if lowered.startswith(_TITLE_PREFIXES):
            flush_all()
            title = stripped.rstrip(":").strip()
            blocks.append(f'<h4 class="resp-title">{_format_inline(title)}</h4>')
            continue

        if _is_subtitle(stripped):
            flush_all()
            title = stripped.rstrip(":").strip()
            blocks.append(f'<h5 class="resp-subtitle">{_format_inline(title)}</h5>')
            continue

        bullet_match = _BULLET_RE.match(stripped)
        if bullet_match:
            flush_paragraph()
            flush_days()
            if list_ordered:
                flush_list()
            list_items.append(_format_bullet_item(bullet_match.group(1).strip()))
            continue

        numbered_match = _NUMBERED_RE.match(stripped)
        if numbered_match:
            flush_paragraph()
            flush_days()
            if list_items and not list_ordered:
                flush_list()
            list_ordered = True
            list_items.append(_format_bullet_item(numbered_match.group(2).strip()))
            continue

        flush_list()
        flush_days()
        paragraph.append(stripped)

    flush_all()
    return "".join(blocks)


# --- Programmes de séjour au format texte libre ---------------------------------

_STANDALONE_DAY_RE = re.compile(r"^Jour\s+(\d+)\s*$", re.IGNORECASE)
_MARKDOWN_DAY_HEADING_RE = re.compile(
    r"^#{1,6}\s*\*{0,4}\s*Jour\s+(\d+)\s*\*{0,4}.*$", re.IGNORECASE
)
_SLOT_HEADER_RE = re.compile(r"^\*\*(?P<label>[^*]+?)\*\*\s*:?\s*$")
_PLAIN_SLOT_RE = re.compile(
    r"^(?P<label>Hébergement|Hebergement|Activité[^:]*|Restauration|Lieux?|Visites?(?:\s+et\s+Activités?)?)\s*:\s*$",
    re.IGNORECASE,
)
_META_LINE_RE = re.compile(
    r"^(?P<key>Coût du transport|Cout du transport|Adresse|Catégorie|Categorie|GPS|Coordonnées GPS|Coordonnees GPS|Coordonnées|Coordonnees|Source|Horaires|Coût|Cout|"
    r"Téléphone|Telephone|Site|Prix|Cuisine|Description)\s*:\s*(?P<value>.+)$",
    re.IGNORECASE,
)
_PLACE_PAREN_RE = re.compile(
    r"^(?P<name>.+?)\s*\((?P<category>[^()]+)\)\s*(?:[—–\-]\s*(?P<desc>.+))?$"
)
_PLACE_DASH_RE = re.compile(r"^(?P<name>.+?)\s+[—–]\s+(?P<desc>.+)$")
_GPS_RE = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)\s*[,;]\s*(-?\d+(?:[.,]\d+)?)\s*$")
_HORAIRES_RE = re.compile(r"\bHoraires\s*:\s*(?P<hours>.+)$", re.IGNORECASE)
_DESTINATION_RE = re.compile(
    r"séjour\s+(?:de\s+\d+\s+jour(?:\(s\)|s)?\s+)?à\s+"
    r"([A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'’\- ]+?)"
    r"(?=[,.;:\n]|\s+établi|\s+selon|$)",
    re.IGNORECASE,
)
_BUDGET_AMOUNT_RE = re.compile(r"(\d[\d\s.,]*)\s*(MAD|EUR|USD|DH|€|\$)", re.IGNORECASE)
_BUDGET_PREFIX_RE = re.compile(
    r"^\s*note\s+concernant\s+le\s+budget\s*:?\s*", re.IGNORECASE
)
_SLOT_KEYS = ("accommodation", "activity", "restaurant", "transport")


def _slot_key_for_label(label: str) -> str:
    """Associe un libellé de section à une clé de créneau connue."""
    lowered = label.lower()
    if any(token in lowered for token in ("héberg", "heberg", "logement", "hôtel", "hotel")):
        return "accommodation"
    if any(token in lowered for token in ("restaur", "repas", "gastronom", "dîner", "diner")):
        return "restaurant"
    if any(token in lowered for token in ("déplacement", "deplacement", "transport")):
        return "transport"
    return "activity"


def _parse_slot_header(line: str) -> str | None:
    """Retourne la clé de créneau si la ligne est un en-tête de section."""
    label = None
    bold_match = _SLOT_HEADER_RE.match(line)
    if bold_match:
        label = bold_match.group("label")
    else:
        plain_match = _PLAIN_SLOT_RE.match(line)
        if plain_match:
            label = plain_match.group("label")
    if not label:
        return None
    cleaned = label.strip().rstrip(":").strip()
    if not cleaned:
        return None
    return _slot_key_for_label(cleaned)


def _parse_place_line(line: str) -> dict[str, Any]:
    """Extrait nom, catégorie et description d'une ligne de lieu."""
    place: dict[str, Any] = {"name": line.strip()}
    paren_match = _PLACE_PAREN_RE.match(line)
    if paren_match:
        place["name"] = paren_match.group("name").strip()
        place["category"] = paren_match.group("category").strip()
        description = (paren_match.group("desc") or "").strip()
    else:
        dash_match = _PLACE_DASH_RE.match(line)
        if dash_match:
            place["name"] = dash_match.group("name").strip()
            description = dash_match.group("desc").strip()
        else:
            description = ""
    if description:
        hours_match = _HORAIRES_RE.search(description)
        if hours_match:
            place["opening_hours"] = hours_match.group("hours").strip()
            description = description[: hours_match.start()].strip()
        if description:
            place["description"] = description
    return place


def _apply_place_meta(place: dict[str, Any], key: str, value: str) -> None:
    """Reporte une ligne « Clé : valeur » sur le lieu courant."""
    lowered = key.lower()
    value = value.strip()
    if lowered == "adresse":
        place["address"] = value
    elif lowered in ("catégorie", "categorie"):
        place["category"] = value
    elif lowered in ("gps", "coordonnées", "coordonnees", "coordonnées gps", "coordonnees gps"):
        gps_match = _GPS_RE.match(value)
        if gps_match:
            place["latitude"] = float(gps_match.group(1).replace(",", "."))
            place["longitude"] = float(gps_match.group(2).replace(",", "."))
        else:
            place.setdefault("extra_meta", []).append(f"GPS : {value}")
    elif lowered == "source":
        source_link = _LINK_RE.fullmatch(value)
        if source_link and _safe_url(unescape(source_link.group(2))):
            place["source_name"] = source_link.group(1)
            place["source_url"] = unescape(source_link.group(2))
        else:
            place["source_name"] = value
    elif lowered in ("coût", "cout"):
        if "indisponible" not in value.casefold():
            place["price"] = value
    elif lowered in ("coût du transport", "cout du transport"):
        place["price"] = value
        if "confirmé" in value.casefold() or "confirme" in value.casefold():
            place["price_reliability"] = "official"
    elif lowered == "horaires":
        place["opening_hours"] = value
    elif lowered in ("téléphone", "telephone"):
        place.setdefault("extra_meta", []).append(f"Téléphone : {value}")
    elif lowered == "site":
        place["website"] = value
    elif lowered == "prix":
        place["price"] = value
    elif lowered == "cuisine":
        place["cuisine"] = value
    elif lowered == "description":
        place["description"] = value
    else:
        place.setdefault("extra_meta", []).append(f"{key} : {value}")


def _finalize_place(place: dict[str, Any]) -> None:
    """Complète les liens dérivables (source cartographique) d'un lieu."""
    if place.get("source_url"):
        return
    latitude = place.get("latitude")
    longitude = place.get("longitude")
    source_name = str(place.get("source_name") or "").lower()
    if isinstance(latitude, (int, float)) and isinstance(longitude, (int, float)):
        if "openstreetmap" in source_name or not source_name:
            place["source_url"] = (
                f"https://www.openstreetmap.org/?mlat={latitude:.5f}"
                f"&mlon={longitude:.5f}#map=17/{latitude:.5f}/{longitude:.5f}"
            )
    elif "openstreetmap" in source_name and place.get("address"):
        place["source_url"] = (
            "https://www.openstreetmap.org/search?query="
            f"{quote(str(place['address']), safe='')}"
        )


def _extract_text_plan(raw: str) -> dict[str, Any] | None:
    """Détecte un programme « Jour N » en texte libre et le structure.

    Retourne None si le texte ne suit pas ce format, afin de conserver le
    rendu Markdown générique pour les autres réponses.
    """
    raw = _normalize_markdown_itinerary(raw)
    lines = raw.split("\n")
    day_positions: list[tuple[int, int]] = []
    for index, line in enumerate(lines):
        match = _STANDALONE_DAY_RE.match(line.strip())
        if match:
            day_positions.append((index, int(match.group(1))))
    if not day_positions:
        return None

    days: list[dict[str, Any]] = []
    for position_index, (start, day_number) in enumerate(day_positions):
        end = (
            day_positions[position_index + 1][0]
            if position_index + 1 < len(day_positions)
            else len(lines)
        )
        item: dict[str, Any] = {"day": day_number}
        current_key: str | None = None
        current_place: dict[str, Any] | None = None
        for line in lines[start + 1 : end]:
            stripped = line.strip()
            if not stripped:
                continue
            slot_key = _parse_slot_header(stripped)
            if slot_key is not None:
                current_key = slot_key
                current_place = None
                continue
            meta_match = _META_LINE_RE.match(stripped)
            if meta_match:
                metadata_key = meta_match.group("key")
                starts_new_place = (
                    metadata_key.casefold() in ("adresse",)
                    and current_place is not None
                    and current_place.get("address")
                )
                if current_place is None or starts_new_place:
                    current_place = {"name": "Nom du lieu non fourni"}
                    if current_key == "transport":
                        item.setdefault("transport_items", []).append(current_place)
                    else:
                        item.setdefault("places", []).append(current_place)
                _apply_place_meta(
                    current_place,
                    metadata_key,
                    meta_match.group("value"),
                )
                continue
            if current_key is None:
                continue
            if current_place is None:
                place = _parse_place_line(stripped)
                if current_key == "transport":
                    item.setdefault("transport_items", []).append(place)
                    current_place = place
                elif current_key in item and isinstance(item.get(current_key), dict):
                    # Plusieurs lieux pour un même créneau : on conserve le
                    # premier en carte principale et les suivants en visites.
                    item.setdefault("places", []).append(place)
                else:
                    item[current_key] = place
                current_place = place
            else:
                previous = str(current_place.get("description") or "").strip()
                current_place["description"] = (
                    f"{previous} {stripped}".strip()
                )
        if not any(isinstance(item.get(key), dict) for key in _SLOT_KEYS) and not item.get("places"):
            return None
        for key in _SLOT_KEYS:
            place = item.get(key)
            if isinstance(place, dict):
                _finalize_place(place)
        for extra_place in item.get("places") or []:
            if isinstance(extra_place, dict):
                _finalize_place(extra_place)
        days.append(item)

    if not days:
        return None

    first_day_line = day_positions[0][0]
    intro_lines = lines[:first_day_line]
    full_text = " ".join(lines)
    destination_match = _DESTINATION_RE.search(full_text)
    budget_match = _BUDGET_AMOUNT_RE.search(full_text)
    budget_label = None
    if budget_match:
        amount = re.sub(r"\s+", " ", budget_match.group(1)).strip()
        budget_label = f"{amount} {budget_match.group(2).upper()}"
    return {
        "days": days,
        "intro_lines": intro_lines,
        "destination": destination_match.group(1).strip() if destination_match else None,
        "budget_label": budget_label,
    }


def _normalize_markdown_itinerary(raw: str) -> str:
    """Normalise les listes Markdown irrégulières avant de structurer les jours.

    Les réponses de certains modèles encapsulent les titres de jours dans des
    ancres HTML/Markdown et les détails de chaque lieu dans une seule puce.
    Cette étape les convertit en lignes que le parseur de programme comprend.
    """
    normalized: list[str] = []
    in_day = False
    slot_labels = {
        "hébergement", "hebergement", "restauration", "lieux et activités",
        "lieux et activites", "visites et activités", "visites et activites",
        "lieux", "activité", "activités", "visites",
        "déplacements", "deplacements", "transport",
    }
    metadata_labels = {
        "adresse", "catégorie", "categorie", "gps", "coordonnées",
        "coordonnees", "coordonnées gps", "coordonnees gps", "source",
        "horaires", "téléphone", "telephone",
        "site", "prix", "coût", "cout", "description", "cuisine",
        "coût du transport", "cout du transport",
    }
    current_slot: str | None = None
    slot_has_item = False

    def append_place_line(value: str) -> None:
        """Sépare les métadonnées compactées par l'agent sur une puce."""
        pieces = re.split(r"\s*[|]\s*", value)
        first = pieces.pop(0).strip()
        # L'agent utilise parfois un tiret long pour introduire Adresse.
        first_parts = re.split(r"\s+[—–]\s+(?=(?:Adresse|GPS|Source|Horaires|Prix|Coût)\s*:)", first, maxsplit=1, flags=re.IGNORECASE)
        normalized.append(first_parts[0].strip())
        if len(first_parts) == 2:
            pieces.insert(0, first_parts[1].strip())
        for piece in pieces:
            piece = piece.strip()
            if piece:
                normalized.append(piece)

    for original in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        heading = _MARKDOWN_DAY_HEADING_RE.match(original.strip())
        if heading:
            normalized.append(f"Jour {heading.group(1)}")
            in_day = True
            continue
        plain_day = _STANDALONE_DAY_RE.match(original.strip())
        if plain_day:
            normalized.append(f"Jour {plain_day.group(1)}")
            in_day = True
            continue
        if not in_day:
            normalized.append(original)
            continue

        line = re.sub(r"^\s*[-•]\s*", "", original).strip()
        line = re.sub(r"\[\]\(https?://[^)]+\)", "", line).strip()
        line = re.sub(r"\*+", "", line).strip()
        if not line:
            normalized.append("")
            continue
        field = re.match(r"^(?P<label>[^:]{2,50})\s*:\s*(?P<value>.*)$", line)
        if field:
            label = field.group("label").strip()
            value = field.group("value").strip()
            key = label.casefold()
            if key in slot_labels:
                current_slot = key
                slot_has_item = False
                normalized.append(f"**{label} :**")
                if value:
                    append_place_line(value)
                    slot_has_item = True
                continue
            # Keep detail labels on their own lines so the existing parser
            # attaches them to the most recent place instead of showing raw Markdown.
            if key in metadata_labels:
                normalized.append(f"{label} : {value}" if value else f"{label} :")
                continue
        if current_slot in {"lieux et activités", "lieux et activites", "lieux", "activité", "activités", "visites"} and slot_has_item:
            normalized.append("**Lieux et Activités :**")
        elif current_slot == "déplacements" and slot_has_item:
            normalized.append("**Déplacements :**")
        append_place_line(line)
        if current_slot:
            slot_has_item = True
    return "\n".join(normalized)


def _budget_notice_html(paragraph: str) -> str:
    """Construit l'encart discret d'information sur le budget indicatif."""
    text = " ".join(line.strip() for line in paragraph.splitlines() if line.strip())
    text = _BUDGET_PREFIX_RE.sub("", text).strip() or text
    return (
        '<aside class="resp-budget-note" role="note" '
        'aria-label="Budget indicatif">'
        f'<span class="resp-budget-icon">{lucide_icon("wallet", size=16)}</span>'
        '<div class="resp-budget-body">'
        '<div class="resp-budget-title">Budget indicatif</div>'
        f'<p class="resp-budget-text">{_format_inline(text)}</p>'
        "</div></aside>"
    )


def _render_intro_blocks(intro_lines: list[str]) -> str:
    """Rend les paragraphes d'introduction et l'encart budget."""
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in intro_lines:
        if line.strip():
            current.append(line)
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)

    parts: list[str] = []
    pending: list[str] = []
    for block in blocks:
        first_line = block[0].strip().lower()
        if first_line.startswith("note concernant le budget"):
            if pending:
                parts.append(
                    f'<div class="resp-standard resp-intro">'
                    f'{_render_standard_html(chr(10).join(pending))}</div>'
                )
                pending = []
            parts.append(_budget_notice_html("\n".join(block)))
        else:
            pending.extend(block + [""])
    if pending:
        parts.append(
            f'<div class="resp-standard resp-intro">'
            f'{_render_standard_html(chr(10).join(pending))}</div>'
        )
    return "".join(parts)


def _render_text_plan(plan: dict[str, Any], raw: str) -> str:
    """Rend un programme de séjour texte en fiche moderne (hero + jours)."""
    from frontend.components.itinerary import _day_card_html, day_nav_html

    days = plan.get("days") or []
    destination = plan.get("destination")
    budget_label = plan.get("budget_label")
    step_count = 0
    for item in days:
        for key in _SLOT_KEYS:
            if isinstance(item.get(key), dict):
                step_count += 1
        step_count += len(item.get("places") or [])

    day_count = len(days)
    day_label = f"{day_count} jour{'s' if day_count > 1 else ''}"
    pills = [
        f'<span class="itinerary-pill">{lucide_icon("compass", size=12)}'
        f"<span>{escape(day_label)}</span></span>"
    ]
    if step_count:
        pills.append(
            f'<span class="itinerary-pill">{lucide_icon("map-pin", size=12)}'
            f"<span>{step_count} étape{'s' if step_count > 1 else ''}</span></span>"
        )
    if budget_label:
        pills.append(
            f'<span class="itinerary-pill itinerary-pill-accent">'
            f'{lucide_icon("wallet", size=12)}<span>≈ {escape(budget_label)} · '
            "indicatif</span></span>"
        )

    title = (
        f"Votre séjour à {escape(destination)}"
        if destination
        else "Votre programme de séjour"
    )
    hero_html = (
        '<section class="itinerary-hero" aria-label="Résumé du séjour">'
        '<div class="itinerary-hero-main">'
        '<div class="itinerary-hero-kicker">'
        f'{lucide_icon("map", size=13)}<span>Programme de voyage</span></div>'
        f'<h3 class="itinerary-hero-title">{title}</h3>'
        f'<div class="itinerary-hero-meta">{"".join(pills)}</div>'
        "</div>"
        f"{day_nav_html(days)}"
        "</section>"
    )

    intro_html = _render_intro_blocks(plan.get("intro_lines") or [])
    days_html = "".join(
        _day_card_html(item, index)
        for index, item in enumerate(days, start=1)
    )
    return (
        f'<div class="resp-trip">{hero_html}{intro_html}'
        f'<div class="itinerary-days">{days_html}</div></div>'
    )
