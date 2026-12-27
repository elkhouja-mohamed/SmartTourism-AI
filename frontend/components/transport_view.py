"""Recherche guidée des trajets interurbains auprès des sites officiels."""

from __future__ import annotations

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
        "description": "Offres de plusieurs transporteurs, dont CTM et Supratours.",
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
        "url": "https://www.uber.com/ma/en/",
        "description": "Vérifier les trajets et la disponibilité dans les villes desservies.",
        "class_name": "taxi",
    },
    {
        "name": "inDrive",
        "kind": "Taxi / VTC",
        "icon": "car-taxi-front",
        "url": "https://indrive.com/en/",
        "description": "Consulter les options de mobilité dans l’application officielle.",
        "class_name": "indrive",
    },
)


def _render_provider_cards() -> None:
    cards = st.columns(min(3, len(_PROVIDERS)), gap="medium")
    for index, provider in enumerate(_PROVIDERS):
        column = cards[index % len(cards)]
        with column:
            st.markdown(
                '<div class="transport-provider-card '
                f'transport-provider-{provider["class_name"]}">'
                '<div class="transport-provider-top">'
                f'<span class="transport-provider-icon">'
                f'{lucide_icon(provider["icon"], size=20)}</span>'
                f'<span class="transport-provider-kind">{provider["kind"]}</span>'
                '</div>'
                f'<h3>{provider["name"]}</h3>'
                f'<p>{provider["description"]}</p>'
                '</div>',
                unsafe_allow_html=True,
            )
            st.link_button(
                f"Rechercher sur {provider['name']}",
                provider["url"],
                type="primary" if provider["name"] == "ONCF Voyages" else "secondary",
                width="stretch",
            )


def render_transport_search() -> None:
    """Présente les plateformes de transport déjà intégrées à l'interface."""
    st.markdown(
        '<div class="transport-intro">'
        f'<span class="transport-intro-icon">{lucide_icon("route", size=21)}</span>'
        '<div><h3>Où rechercher un moyen de transport ?</h3>'
        '<p>Choisissez une plateforme ci-dessous pour rechercher des trajets en train, '
        'autocar, avion, taxi ou en combinant plusieurs modes.</p>'
        '</div></div>',
        unsafe_allow_html=True,
    )
    st.info(
        "Les horaires, prix et places dépendent de la liaison et de la date. "
        "Vérifiez les tarifs et disponibilités auprès de l’opérateur avant de réserver. "
        "SmartTourism AI ne récupère ni ne confirme ces données dans cette section."
    )
    _render_provider_cards()
