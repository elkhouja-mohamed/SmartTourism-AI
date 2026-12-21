"""Mise en forme structurée et lisible des réponses de l'agent.

Le texte brut renvoyé par l'agent (repli sans LLM ou réponse Markdown) est
converti en blocs HTML sémantiques : titres, sous-titres, paragraphes, listes
à puces ou numérotées et cartes « Jour N » pour les programmes de séjour.
Tout contenu dynamique est échappé avant insertion dans le HTML.
"""

from __future__ import annotations

import re
from html import escape, unescape
from urllib.parse import urlparse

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


def _format_inline(text: str) -> str:
    """Échappe le HTML puis applique un formatage Markdown minimal et sûr."""
    escaped = escape(text)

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
    return escaped


def _format_bullet_item(text: str) -> str:
    """Met en valeur le libellé d'un élément « Libellé : valeur »."""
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
