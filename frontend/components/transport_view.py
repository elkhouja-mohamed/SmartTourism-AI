"""Recherche guidée des trajets interurbains auprès des sites officiels."""

from __future__ import annotations

from datetime import date
from html import escape
from typing import Any

import streamlit as st

from frontend.components.icons import lucide_icon

_PROVIDERS = (
    {
        "name": "ONCF Voyages",
        "kind": "Train",
        "icon": "train-front",
        "url": "https://www.oncf-voyages.ma/",
        "description": "Horaires, classes, tarifs et disponibilité des trains.",
        "class_name": "train",
    },
    {
        "name": "CTM",
        "kind": "Autocar",
        "icon": "bus",
        "url": "https://booking.ctm.ma/",
        "description": "Recherche officielle des trajets et billets CTM.",
        "class_name": "ctm",
    },
    {
        "name": "marKoub",
        "kind": "Comparateur d’autocars",
        "icon": "bus",
        "url": "https://markoub.ma/",
        "description": "Offres des transporteurs partenaires, dont CTM et Supratours.",
        "class_name": "bus",
    },
    {
        "name": "Google Flights",
        "kind": "Avion",
        "icon": "plane",
        "url": "https://www.google.com/travel/flights",
        "description": "Recherche de vols et comparaison des itinéraires aériens.",
        "class_name": "flight",
    },
    {
        "name": "Rome2Rio",
        "kind": "Multimodal",
        "icon": "route",
        "url": "https://www.rome2rio.com/",
        "description": "Explorer les combinaisons train, autocar, avion et ferry.",
        "class_name": "multi",
    },
    {
        "name": "Uber",
        "kind": "Taxi / VTC",
        "icon": "car-taxi-front",
        "url": "https://m.uber.com/",
        "description": "Vérifier les trajets et la disponibilité dans les villes desservies.",
        "class_name": "taxi",
    },
)


def _program_cities(program: dict[str, Any]) -> list[str]:
    """Récupère les villes déjà déclarées dans le programme, sans les deviner."""
    cities: list[str] = []
    for day in program.get("items") or []:
        if not isinstance(day, dict):
            continue
        places = [place for place in day.get("places") or [] if isinstance(place, dict)]
        places.extend(
            place
            for key in ("accommodation", "activity", "restaurant")
            if isinstance((place := day.get(key)), dict)
        )
        for place in places:
            city = str(place.get("city") or "").strip()
            if city and city.casefold() not in {value.casefold() for value in cities}:
                cities.append(city)
    return cities


def _program_check_in(program: dict[str, Any]) -> date | None:
    value = program.get("check_in_date")
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _render_provider_cards(search: dict[str, Any] | None = None) -> None:
    if search:
        origin = str(search["origin"])
        destination = str(search["destination"])
        departure_date = search["date"]
        passengers = int(search["passengers"])
        st.markdown(
            '<div class="transport-query-summary">'
            f'<span>{lucide_icon("map-pin", size=15)}{escape(origin)}</span>'
            f'<span class="transport-query-arrow">{lucide_icon("arrow-right", size=15)}</span>'
            f'<span>{lucide_icon("map-pin", size=15)}{escape(destination)}</span>'
            f'<span class="transport-query-detail">{lucide_icon("calendar-days", size=14)}'
            f'{departure_date.strftime("%d/%m/%Y")}</span>'
            f'<span class="transport-query-detail">{lucide_icon("users", size=14)}'
            f'{passengers} voyageur(s)</span>'
            '</div>',
            unsafe_allow_html=True,
        )
    st.info(
        "Les opérateurs ne fournissent pas de connecteur public documenté dans ce projet. "
        "Les horaires, durées, tarifs et places restent donc indisponibles ici jusqu’à "
        "leur confirmation sur le site du transporteur. Aucun montant n’est ajouté au budget."
    )

    cards = st.columns(3, gap="medium")
    for index, provider in enumerate(_PROVIDERS):
        column = cards[index % len(cards)]
        with column:
            st.markdown(
                '<div class="transport-provider-card '
                f'transport-provider-{provider["class_name"]}">'
                '<div class="transport-provider-top">'
                f'<span class="transport-provider-icon">'
                f'{lucide_icon(provider["icon"], size=20)}</span>'
                f'<span class="transport-provider-kind">{escape(provider["kind"])}</span>'
                '</div>'
                f'<h3>{escape(provider["name"])}</h3>'
                f'<p>{escape(provider["description"])}</p>'
                '</div>',
                unsafe_allow_html=True,
            )
            st.link_button(
                f"Rechercher sur {provider['name']}",
                provider["url"],
                type="primary" if provider["name"] == "ONCF Voyages" else "secondary",
                width="stretch",
            )


def render_transport_search(program: dict[str, Any]) -> None:
    """Présente les trajets à rechercher et renvoie vers les sources officielles."""
    cities = _program_cities(program)
    default_origin = cities[0] if len(cities) >= 2 else ""
    default_destination = cities[-1] if len(cities) >= 2 else ""
    check_in = _program_check_in(program)
    try:
        passengers = max(1, min(9, int(program.get("adults") or 1)))
    except (TypeError, ValueError):
        passengers = 1

    st.markdown(
        '<div class="transport-intro">'
        f'<span class="transport-intro-icon">{lucide_icon("route", size=21)}</span>'
        '<div><h3>Comparer les trajets interurbains</h3>'
        '<p>Indiquez votre liaison et consultez les offres directement auprès des opérateurs. '
        'Les prix et disponibilités ne sont repris que lorsqu’une source fiable les confirme.</p>'
        '</div></div>',
        unsafe_allow_html=True,
    )

    with st.form("planning_transport_search_form", border=False):
        origin_col, destination_col = st.columns(2, gap="medium")
        origin = origin_col.text_input(
            "Ville de départ",
            value=default_origin,
            placeholder="Ex. Casablanca",
            key="planning_transport_origin",
        )
        destination = destination_col.text_input(
            "Ville d’arrivée",
            value=default_destination,
            placeholder="Ex. Rabat",
            key="planning_transport_destination",
        )
        date_col, passengers_col = st.columns(2, gap="medium")
        departure_date = date_col.date_input(
            "Date du trajet",
            value=check_in,
            key="planning_transport_date",
            help="La date est nécessaire pour vérifier les horaires et tarifs auprès du transporteur.",
        )
        passenger_count = passengers_col.number_input(
            "Voyageurs",
            min_value=1,
            max_value=9,
            value=passengers,
            step=1,
            key="planning_transport_passengers",
        )
        submitted = st.form_submit_button(
            "Préparer la recherche officielle",
            type="primary",
            width="stretch",
        )

    if submitted:
        cleaned_origin = origin.strip()
        cleaned_destination = destination.strip()
        if len(cleaned_origin) < 2 or len(cleaned_destination) < 2:
            st.warning("Renseignez les villes de départ et d’arrivée.")
        elif cleaned_origin.casefold() == cleaned_destination.casefold():
            st.warning("Les villes de départ et d’arrivée doivent être différentes.")
        else:
            st.session_state["planning_transport_search"] = {
                "origin": cleaned_origin,
                "destination": cleaned_destination,
                "date": departure_date,
                "passengers": int(passenger_count),
                "program_updated_at": program.get("updated_at"),
            }

    search = st.session_state.get("planning_transport_search")
    if (
        isinstance(search, dict)
        and search.get("program_updated_at") == program.get("updated_at")
    ):
        _render_provider_cards(search)
    else:
        _render_provider_cards()
