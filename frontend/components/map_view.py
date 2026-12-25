"""Cartes interactives Folium/OpenStreetMap réutilisables.

Le module transforme les lieux renvoyés par les outils touristiques et les
programmes jour par jour en une carte interactive : marqueurs par catégorie,
légende, popups détaillés et tracés des déplacements de chaque journée.
"""

from __future__ import annotations

from typing import Any

import folium
import streamlit as st
from streamlit_folium import st_folium

from tools.routing import normalize_routing_url

# (libellé, couleur, icône FontAwesome)
CATEGORY_STYLES: dict[str, tuple[str, str, str]] = {
    "culture": ("Culture & patrimoine", "#7c3aed", "university"),
    "nature": ("Nature & panoramas", "#16a34a", "tree"),
    "restaurant": ("Restaurants & cafés", "#ea580c", "cutlery"),
    "accommodation": ("Hébergements", "#0f766e", "bed"),
    "activity": ("Activités & loisirs", "#2563eb", "ticket"),
    "shopping": ("Shopping & marchés", "#db2777", "shopping-bag"),
    "other": ("Autres lieux", "#64748b", "map-marker"),
}

_DAY_COLORS = (
    "#0f766e",
    "#2563eb",
    "#ea580c",
    "#7c3aed",
    "#db2777",
    "#16a34a",
    "#b45309",
    "#0891b2",
)

_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "restaurant": (
        "restaurant",
        "cafe",
        "fast_food",
        "bar",
        "pub",
        "food_court",
        "cuisine",
    ),
    "accommodation": (
        "hotel",
        "hostel",
        "guest_house",
        "motel",
        "camp_site",
        "chalet",
        "apartment",
        "riad",
        "accommodation",
        "lodging",
    ),
    "activity": (
        "activity",
        "sports_centre",
        "stadium",
        "theatre",
        "cinema",
        "nightclub",
        "amusement",
        "leisure",
        "sport",
    ),
    "nature": (
        "park",
        "garden",
        "viewpoint",
        "nature_reserve",
        "beach",
        "peak",
        "water",
        "forest",
    ),
    "culture": (
        "museum",
        "gallery",
        "monument",
        "memorial",
        "artwork",
        "attraction",
        "historic",
        "castle",
        "ruins",
        "archaeological",
        "place_of_worship",
        "tourism",
    ),
    "shopping": ("shop", "marketplace", "mall", "souk"),
}


def category_key(place: dict[str, Any]) -> str:
    """Associe un lieu à une catégorie de légende."""
    category = str(place.get("category") or "").lower()
    for key, keywords in _CATEGORY_KEYWORDS.items():
        if any(keyword in category for keyword in keywords):
            return key
    raw = " ".join(
        str(place.get(field) or "").lower()
        for field in ("category", "name", "description")
    )
    for key, keywords in _CATEGORY_KEYWORDS.items():
        if any(keyword in raw for keyword in keywords):
            return key
    return "other"


def _coordinates(place: dict[str, Any]) -> tuple[float, float] | None:
    latitude = place.get("latitude")
    longitude = place.get("longitude")
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def _popup_html(place: dict[str, Any], *, day: int | None = None) -> str:
    name = str(place.get("name") or "Lieu sans nom")
    category = str(place.get("category") or "lieu")
    rows: list[str] = [f"<strong>{name}</strong>"]
    if day is not None:
        rows.append(f"<em>Jour {day}</em>")
    rows.append(f"<span style='color:#64748b'>{category}</span>")
    for key, label in (
        ("address", "Adresse"),
        ("cuisine", "Cuisine"),
        ("opening_hours", "Horaires"),
        ("price", "Prix"),
        ("availability", "Disponibilité"),
        ("description", "Description"),
    ):
        value = place.get(key)
        if value:
            rows.append(f"<br><b>{label} :</b> {value}")
    source_url = place.get("source_url")
    if source_url:
        source_url = normalize_routing_url(str(source_url))
        rows.append(
            f"<br><a href='{source_url}' target='_blank' rel='noopener'>"
            "Voir la source</a>"
        )
    return "<div style='min-width:180px;max-width:280px'>" + "".join(rows) + "</div>"


def _program_points(program: dict[str, Any] | None) -> list[tuple[int, dict[str, Any]]]:
    """Retourne les points d'un programme avec leur numéro de jour."""
    if not isinstance(program, dict):
        return []
    points: list[tuple[int, dict[str, Any]]] = []
    for item in program.get("items") or []:
        if not isinstance(item, dict):
            continue
        try:
            day = int(item.get("day"))
        except (TypeError, ValueError):
            continue
        for place in item.get("places") or []:
            if isinstance(place, dict):
                points.append((day, place))
        for key in ("restaurant", "accommodation", "activity"):
            place = item.get(key)
            if isinstance(place, dict):
                points.append((day, place))
    return points


def collect_map_places(
    places: list[dict[str, Any]] | None,
    program: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Fusionne, déduplique et annote les lieux à afficher sur la carte."""
    collected: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()

    def _add(place: dict[str, Any], day: int | None = None) -> None:
        if not isinstance(place, dict) or _coordinates(place) is None:
            return
        key = (
            place.get("name"),
            round(float(place["latitude"]), 5),
            round(float(place["longitude"]), 5),
        )
        if key in seen:
            return
        seen.add(key)
        enriched = dict(place)
        enriched["_map_category"] = category_key(place)
        if day is not None:
            enriched["_map_day"] = day
        collected.append(enriched)

    for place in places or []:
        _add(place)
    for day, place in _program_points(program):
        _add(place, day)
    return collected


def build_map(
    places: list[dict[str, Any]] | None,
    program: dict[str, Any] | None = None,
    *,
    center: tuple[float, float] | None = None,
    zoom: int = 13,
) -> folium.Map | None:
    """Construit une carte Folium, ou None si aucun lieu géolocalisé."""
    map_places = collect_map_places(places, program)
    if not map_places and center is None:
        return None

    if center is None:
        latitudes = [float(place["latitude"]) for place in map_places]
        longitudes = [float(place["longitude"]) for place in map_places]
        center = (sum(latitudes) / len(latitudes), sum(longitudes) / len(longitudes))

    fmap = folium.Map(
        location=list(center),
        zoom_start=zoom,
        tiles="OpenStreetMap",
        control_scale=True,
    )

    groups: dict[str, folium.FeatureGroup] = {}
    counts: dict[str, int] = {}
    for key, (label, _color, _icon) in CATEGORY_STYLES.items():
        groups[key] = folium.FeatureGroup(name=label, show=True)
        counts[key] = 0

    for place in map_places:
        key = str(place.get("_map_category") or "other")
        color = CATEGORY_STYLES.get(key, CATEGORY_STYLES["other"])[1]
        day = place.get("_map_day")
        tooltip = str(place.get("name") or "Lieu")
        if day is not None:
            tooltip = f"Jour {day} · {tooltip}"
        folium.CircleMarker(
            location=[float(place["latitude"]), float(place["longitude"])],
            radius=8,
            color=color,
            weight=2,
            fill=True,
            fill_color=color,
            fill_opacity=0.85,
            tooltip=tooltip,
            popup=folium.Popup(
                _popup_html(place, day=day if isinstance(day, int) else None),
                max_width=300,
            ),
        ).add_to(groups[key])
        counts[key] += 1

    for key, group in groups.items():
        if counts[key]:
            group.add_to(fmap)

    # Tracés des déplacements jour par jour.
    day_points: dict[int, list[list[float]]] = {}
    for day, place in _program_points(program):
        coordinates = _coordinates(place)
        if coordinates is None:
            continue
        day_points.setdefault(day, []).append(list(coordinates))
    for day in sorted(day_points):
        points = day_points[day]
        if len(points) < 2:
            continue
        folium.PolyLine(
            locations=points,
            color=_DAY_COLORS[(day - 1) % len(_DAY_COLORS)],
            weight=4,
            opacity=0.85,
            tooltip=f"Itinéraire du jour {day}",
        ).add_to(fmap)

    folium.LayerControl(collapsed=False).add_to(fmap)

    # Leaflet limite la hauteur du panneau des calques en la fixant au moment
    # de l'ouverture : dans une iframe Streamlit, la hauteur calculée peut être
    # trop petite et bloquer le défilement. On laisse le panneau s'adapter à la
    # carte et défiler nativement (molette + barre de défilement) si besoin.
    layer_control_style = """
    <style>
      .leaflet-control-layers-expanded {
        max-width: 250px;
        font-family: system-ui, sans-serif;
      }
      .leaflet-control-layers-expanded .leaflet-control-layers-list {
        height: auto !important;
        max-height: calc(100vh - 80px) !important;
        overflow-y: auto !important;
        overflow-x: hidden !important;
        overscroll-behavior: contain;
        padding-right: 6px;
        scrollbar-width: thin;
      }
      .leaflet-control-layers-expanded .leaflet-control-layers-list::-webkit-scrollbar {
        width: 8px;
      }
      .leaflet-control-layers-expanded .leaflet-control-layers-list::-webkit-scrollbar-track {
        background: #e2e8f0;
        border-radius: 4px;
      }
      .leaflet-control-layers-expanded .leaflet-control-layers-list::-webkit-scrollbar-thumb {
        background: #94a3b8;
        border-radius: 4px;
      }
    </style>
    """
    fmap.get_root().html.add_child(folium.Element(layer_control_style))

    legend_rows = "".join(
        f"<div style='display:flex;align-items:center;gap:6px;margin:2px 0'>"
        f"<span style='width:12px;height:12px;border-radius:50%;"
        f"background:{color};display:inline-block'></span>"
        f"<span>{label}</span></div>"
        for label, color, _icon in CATEGORY_STYLES.values()
    )
    legend = f"""
    <div style="position:fixed;bottom:18px;left:18px;z-index:9999;
                background:rgba(255,255,255,0.94);padding:10px 12px;
                border-radius:10px;box-shadow:0 2px 10px rgba(15,61,62,0.18);
                font:12px/1.5 system-ui,sans-serif;color:#0f3d3e">
      <div style="font-weight:700;margin-bottom:4px">Légende</div>
      {legend_rows}
      <div style="margin-top:6px;color:#64748b">Lignes = déplacements du jour</div>
    </div>
    """
    fmap.get_root().html.add_child(folium.Element(legend))
    return fmap


def render_map(
    places: list[dict[str, Any]] | None,
    program: dict[str, Any] | None = None,
    *,
    key: str,
    height: int = 520,
    center: tuple[float, float] | None = None,
    zoom: int = 13,
) -> None:
    """Affiche la carte dans Streamlit ou un message si aucune coordonnée."""
    fmap = build_map(places, program, center=center, zoom=zoom)
    if fmap is None:
        st.info(
            "Aucun lieu géolocalisé n'est disponible pour afficher la carte. "
            "Les résultats textuels restent consultables ci-dessous."
        )
        return
    st_folium(
        fmap,
        width=None,
        height=height,
        returned_objects=[],
        key=key,
    )
