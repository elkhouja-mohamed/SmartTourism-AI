"""Icônes Lucide réutilisables (SVG inline et masques CSS).

Le projet n'utilise plus d'émojis dans l'interface : chaque pictogramme est
issu de la même bibliothèque (Lucide) avec une épaisseur de trait uniforme.
"""

from __future__ import annotations

from collections.abc import Iterable
from html import escape
from pathlib import Path
from urllib.parse import quote

ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"


def asset_path(name: str) -> str:
    """Retourne le chemin absolu d'un fichier d'icône/avatar du frontend."""
    return str(ASSETS_DIR / name)

# Contenu interne des icônes Lucide utilisées dans l'application.
LUCIDE_ICONS: dict[str, str] = {
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/>'
    ),
    "cloud-sun": (
        '<path d="M12 2v2m-4.93.93 1.42 1.42M4 12H2m10 0a4 4 0 0 0-7.74-1.5"/>'
        '<path d="M5 18h12a4 4 0 0 0 .3-8A6 6 0 0 0 6 11a3.5 3.5 0 0 0-1 7Z"/>'
    ),
    "cloud": (
        '<path d="M20 16.2A4 4 0 0 0 19 8.3 6 6 0 0 0 7.1 9.8 4.5 4.5 0 0 0 8 18h10a4 4 0 0 0 2-1.8Z"/>'
    ),
    "cloud-fog": (
        '<path d="M20 14.5A4 4 0 0 0 19 6.6 6 6 0 0 0 7.1 8.1 4.5 4.5 0 0 0 8 16h10a4 4 0 0 0 2-1.5Z"/>'
        '<path d="M4 19h16M7 22h10"/>'
    ),
    "cloud-drizzle": (
        '<path d="M20 14.5A4 4 0 0 0 19 6.6 6 6 0 0 0 7.1 8.1 4.5 4.5 0 0 0 8 16h10a4 4 0 0 0 2-1.5Z"/>'
        '<path d="M8 19v1m4-1v2m4-2v1"/>'
    ),
    "cloud-rain": (
        '<path d="M20 13.5A4 4 0 0 0 19 5.6 6 6 0 0 0 7.1 7.1 4.5 4.5 0 0 0 8 15h10a4 4 0 0 0 2-1.5Z"/>'
        '<path d="m8 18-1 2m6-2-1 2m6-2-1 2"/>'
    ),
    "cloud-snow": (
        '<path d="M20 12.5A4 4 0 0 0 19 4.6 6 6 0 0 0 7.1 6.1 4.5 4.5 0 0 0 8 14h10a4 4 0 0 0 2-1.5Z"/>'
        '<path d="M8 18h.01M12 20h.01M16 18h.01"/>'
    ),
    "cloud-lightning": (
        '<path d="M20 11.5A4 4 0 0 0 19 3.6 6 6 0 0 0 7.1 5.1 4.5 4.5 0 0 0 8 13h10a4 4 0 0 0 2-1.5Z"/>'
        '<path d="m13 14-3 4h4l-3 4"/>'
    ),
    "thermometer": (
        '<path d="M14 14.76V5a2 2 0 0 0-4 0v9.76a4 4 0 1 0 4 0Z"/>'
        '<path d="M12 11v6"/>'
    ),
    "droplets": (
        '<path d="M7 16.3A3.5 3.5 0 1 1 2 13.1C2 11.2 7 5 7 5s5 6.2 5 8.1a3.5 3.5 0 0 1-5 3.2Z"/>'
        '<path d="M16 18a3 3 0 0 0 5-2.2C21 14.2 16 8 16 8s-2.2 2.8-3.6 5"/>'
    ),
    "globe": (
        '<circle cx="12" cy="12" r="10"/>'
        '<path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/>'
        '<path d="M2 12h20"/>'
    ),
    "compass": (
        '<circle cx="12" cy="12" r="10"/>'
        '<polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>'
    ),
    "map": (
        '<path d="M9 20 3 17V4l6 3 6-3 6 3v13l-6-3-6 3z"/>'
        '<path d="M9 7v13M15 4v13"/>'
    ),
    "map-pin": (
        '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0'
        'C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/>'
        '<circle cx="12" cy="10" r="3"/>'
    ),
    "wallet": (
        '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3'
        'a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/>'
        '<path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>'
    ),
    "log-in": (
        '<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/>'
        '<polyline points="10 17 15 12 10 7"/>'
        '<line x1="15" x2="3" y1="12" y2="12"/>'
    ),
    "log-out": (
        '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>'
        '<polyline points="16 17 21 12 16 7"/>'
        '<line x1="21" x2="9" y1="12" y2="12"/>'
    ),
    "user-plus": (
        '<path d="M2 21a8 8 0 0 1 13.292-6"/>'
        '<circle cx="10" cy="8" r="5"/>'
        '<path d="M19 16v6"/><path d="M22 19h-6"/>'
    ),
    "user-round": (
        '<circle cx="12" cy="8" r="5"/>'
        '<path d="M20 21a8 8 0 0 0-16 0"/>'
    ),
    "shield-check": (
        '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6'
        'a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 '
        '17 5 19 5a1 1 0 0 1 1 1z"/>'
        '<path d="m9 12 2 2 4-4"/>'
    ),
    "lock": (
        '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/>'
        '<path d="M7 11V7a5 5 0 0 1 10 0v4"/>'
    ),
    "utensils": (
        '<path d="M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2"/>'
        '<path d="M7 2v20"/>'
        '<path d="M21 15V2a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2h3Zm0 0v7"/>'
    ),
    "bed-double": (
        '<path d="M2 20v-8a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v8"/>'
        '<path d="M4 10V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v4"/>'
        '<path d="M12 4v6"/><path d="M2 18h20"/>'
    ),
    "ticket": (
        '<path d="M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2'
        'a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z"/>'
        '<path d="M13 5v2"/><path d="M13 17v2"/><path d="M13 11v2"/>'
    ),
    "message-circle": (
        '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>'
    ),
    "message-square-text": (
        '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>'
        '<path d="M13 8H7"/><path d="M17 12H7"/>'
    ),
    "route": (
        '<circle cx="6" cy="19" r="3"/>'
        '<path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/>'
        '<circle cx="18" cy="5" r="3"/>'
    ),
    "arrow-right": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    "calendar-days": (
        '<rect width="18" height="18" x="3" y="4" rx="2"/>'
        '<path d="M16 2v4M8 2v4M3 10h18"/>'
        '<path d="M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01"/>'
    ),
    "users": (
        '<path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/>'
        '<circle cx="10" cy="7" r="4"/>'
        '<path d="M20 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>'
    ),
    "bus": (
        '<path d="M8 6v6M16 6v6M2 12h20"/>'
        '<path d="M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v11H4z"/>'
        '<path d="M6 17v2M18 17v2M7 12v.01M17 12v.01"/>'
    ),
    "train-front": (
        '<rect width="16" height="16" x="4" y="3" rx="2"/>'
        '<path d="M4 11h16M12 3v8M8 19l-2 3M16 19l2 3"/>'
        '<path d="M8 15h.01M16 15h.01"/>'
    ),
    "plane": (
        '<path d="M17.8 19.2 16 11l3.5-3.5a2.12 2.12 0 0 0-3-3L13 8 4.8 6.2'
        'c-.5-.1-1 .1-1.2.6l-.4.8c-.2.5 0 1.1.5 1.3l5.5 2.8-3.4 3.4-2.1-.4c-.4-.1-.8.1-1 .5l-.3.6c-.2.4-.1.9.3 1.2l2.6 1.4 1.4 2.6c.2.4.8.5 1.2.3l.6-.3c.4-.2.6-.6.5-1l-.4-2.1 3.4-3.4 2.8 5.5c.2.5.8.7 1.3.5l.8-.4c.4-.2.7-.7.6-1.2Z"/>'
    ),
    "car-taxi-front": (
        '<path d="M10 2h4M7 14h.01M17 14h.01"/>'
        '<path d="m5 6-2 5v8h18v-8l-2-5a2 2 0 0 0-2-1H7a2 2 0 0 0-2 1Z"/>'
        '<path d="M3 11h18M5 19v2M19 19v2"/>'
    ),
    "lightbulb": (
        '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8'
        'c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/>'
        '<path d="M9 18h6"/><path d="M10 22h4"/>'
    ),
    "square-pen": (
        '<path d="M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>'
        '<path d="M18.375 2.625a2.121 2.121 0 1 1 3 3L12 15l-4 1 1-4Z"/>'
    ),
    "trash-2": (
        '<path d="M3 6h18"/>'
        '<path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>'
        '<path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>'
        '<line x1="10" x2="10" y1="11" y2="17"/>'
        '<line x1="14" x2="14" y1="11" y2="17"/>'
    ),
    "rotate-ccw": (
        '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>'
        '<path d="M3 3v5h5"/>'
    ),
    "book-open": (
        '<path d="M12 7v14"/>'
        '<path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 '
        '4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/>'
    ),
    "link": (
        '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>'
        '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>'
    ),
    "external-link": (
        '<path d="M15 3h6v6"/><path d="m10 14 11-11"/>'
        '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'
    ),
    "clock": (
        '<circle cx="12" cy="12" r="10"/>'
        '<path d="M12 6v6l4 2"/>'
    ),
    "receipt-text": (
        '<path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/>'
        '<path d="M14 8H8"/><path d="M16 12H8"/><path d="M13 16H8"/>'
    ),
    "bot": (
        '<path d="M12 8V4H8"/>'
        '<rect width="16" height="12" x="4" y="8" rx="2"/>'
        '<path d="M2 14h2"/><path d="M20 14h2"/>'
        '<path d="M15 13v2"/><path d="M9 13v2"/>'
    ),
    "sparkles": (
        '<path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 '
        '1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912'
        'a2 2 0 0 1-1.275-1.275L12 3Z"/>'
        '<path d="M5 3v4"/><path d="M19 17v4"/><path d="M3 5h4"/><path d="M17 19h2"/>'
    ),
    "layout-dashboard": (
        '<rect width="7" height="7" x="3" y="3" rx="1.6"/>'
        '<rect width="7" height="7" x="14" y="3" rx="1.6"/>'
        '<rect width="7" height="7" x="14" y="14" rx="1.6"/>'
        '<rect width="7" height="7" x="3" y="14" rx="1.6"/>'
    ),
    "message-square": (
        '<path d="M21 15a2 2 0 0 1-2 2H8l-4 4V5a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2z"/>'
        '<path d="M8 9h8M8 13h5"/>'
    ),
}


def lucide_icon(
    name: str,
    *,
    size: int | str = 18,
    class_name: str = "",
    stroke_width: float = 1.8,
    title: str | None = None,
) -> str:
    """Retourne le SVG inline d'une icône Lucide."""
    try:
        inner = LUCIDE_ICONS[name]
    except KeyError as exc:  # pragma: no cover - garde-fou développeur
        raise ValueError(f"Icône Lucide inconnue : {name}") from exc

    classes = f"lucide lucide-{name}"
    if class_name:
        classes = f"{classes} {class_name}"

    accessibility = 'aria-hidden="true"'
    title_markup = ""
    if title:
        title_escape = escape(title)
        accessibility = f'role="img" aria-label="{title_escape}"'
        title_markup = f"<title>{title_escape}</title>"

    return (
        f'<svg class="{classes}" xmlns="http://www.w3.org/2000/svg" '
        f'width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="{stroke_width}" '
        f'stroke-linecap="round" stroke-linejoin="round" {accessibility}>'
        f"{title_markup}{inner}</svg>"
    )


def lucide_mask_url(name: str) -> str:
    """Retourne une URL data encodée utilisable comme masque CSS."""
    inner = LUCIDE_ICONS.get(name)
    if inner is None:  # pragma: no cover - garde-fou développeur
        raise ValueError(f"Icône Lucide inconnue : {name}")
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        'fill="none" stroke="black" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round">'
        f"{inner}</svg>"
    )
    return f'url("data:image/svg+xml,{quote(svg, safe="")}")'


def lucide_widget_css(targets: Iterable[tuple[str, str]]) -> str:
    """Génère le CSS qui ajoute des icônes Lucide aux widgets Streamlit.

    ``targets`` associe un sélecteur CSS (bouton, résumé d'expander, bouton de
    popover) au nom de l'icône Lucide correspondante.
    """
    resolved = list(targets)
    if not resolved:
        return ""
    icon_names = sorted({icon for _selector, icon in resolved})
    variables = "\n".join(
        f"        --lucide-{name}: {lucide_mask_url(name)};"
        for name in icon_names
    )
    assignments = "\n".join(
        f"    {selector} {{ --lucide-icon: var(--lucide-{icon}); }}"
        for selector, icon in resolved
    )
    selectors = ",\n    ".join(selector for selector, _icon in resolved)
    return f"""
<style>
    :root {{
{variables}
    }}
{assignments}
    :is(
    {selectors}
    )::before {{
        content: "";
        display: inline-block;
        flex: 0 0 auto;
        width: 1em;
        height: 1em;
        margin-right: 0.4rem;
        vertical-align: -0.15em;
        background-color: currentColor;
        -webkit-mask-image: var(--lucide-icon);
        mask-image: var(--lucide-icon);
        -webkit-mask-repeat: no-repeat;
        mask-repeat: no-repeat;
        -webkit-mask-position: center;
        mask-position: center;
        -webkit-mask-size: contain;
        mask-size: contain;
        pointer-events: none;
    }}
</style>
"""
