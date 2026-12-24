"""Prévisions météorologiques réelles via l'API publique Open-Meteo."""

from __future__ import annotations

from datetime import date, timedelta
from html import escape
from typing import Any

import requests
import streamlit as st

from frontend.components.icons import lucide_icon


_GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_WEATHER_LABELS = {
    0: "Ciel dégagé", 1: "Peu nuageux", 2: "Partiellement nuageux",
    3: "Couvert", 45: "Brouillard", 48: "Brouillard givrant",
    51: "Bruine légère", 53: "Bruine modérée", 55: "Bruine dense",
    56: "Bruine verglaçante légère", 57: "Bruine verglaçante dense",
    61: "Pluie faible", 63: "Pluie modérée", 65: "Pluie forte",
    66: "Pluie verglaçante légère", 67: "Pluie verglaçante forte",
    71: "Neige faible", 73: "Neige modérée", 75: "Neige forte",
    77: "Grains de neige", 80: "Averses faibles", 81: "Averses modérées",
    82: "Averses violentes", 85: "Averses de neige faibles",
    86: "Averses de neige fortes", 95: "Orage", 96: "Orage avec grêle légère",
    99: "Orage avec forte grêle",
}
_WEEKDAYS_FR = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def _weather_icon(code: int) -> tuple[str, str]:
    """Associe un code WMO à une icône Lucide et une tonalité visuelle."""
    if code == 0:
        return "sun", "sunny"
    if code in (1, 2):
        return "cloud-sun", "partly"
    if code in (3,):
        return "cloud", "cloudy"
    if code in (45, 48):
        return "cloud-fog", "fog"
    if 51 <= code <= 57:
        return "cloud-drizzle", "rain"
    if 61 <= code <= 67 or 80 <= code <= 82:
        return "cloud-rain", "rain"
    if 71 <= code <= 77 or 85 <= code <= 86:
        return "cloud-snow", "snow"
    if code >= 95:
        return "cloud-lightning", "storm"
    return "cloud", "cloudy"


@st.cache_data(ttl=1800, show_spinner=False)
def _fetch_forecast(destination: str, start: str, days: int) -> dict[str, Any]:
    """Géocode la destination puis demande les prévisions quotidiennes."""
    response = requests.get(
        _GEOCODING_URL,
        params={"name": destination, "count": 1, "language": "fr", "format": "json"},
        timeout=12,
    )
    response.raise_for_status()
    results = response.json().get("results") or []
    if not results:
        raise LookupError("Destination introuvable par le service de géocodage.")
    place = results[0]
    start_date = date.fromisoformat(start)
    end_date = start_date + timedelta(days=days - 1)
    today = date.today()
    # Open-Meteo fournit une prévision jusqu'à 16 jours. N'affichons jamais
    # des dates éloignées comme s'il s'agissait d'une observation réelle.
    if start_date < today or start_date > today + timedelta(days=15):
        return {"place": place, "daily": None, "reason": "outside_forecast"}
    forecast_days = min(days, (today + timedelta(days=15) - start_date).days + 1)
    weather = requests.get(
        _FORECAST_URL,
        params={
            "latitude": place["latitude"], "longitude": place["longitude"],
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum",
            "timezone": "auto", "start_date": start_date.isoformat(),
            "end_date": min(end_date, today + timedelta(days=15)).isoformat(),
        },
        timeout=12,
    )
    weather.raise_for_status()
    return {"place": place, "daily": weather.json().get("daily"), "reason": None,
            "forecast_days": forecast_days}


def render_weather(destination: str, *, days: int, start_date: date | None) -> None:
    """Affiche uniquement les prévisions renvoyées par Open-Meteo."""
    st.markdown(
        '<div class="weather-hero">'
        '<div class="weather-hero-icon">'
        f'{lucide_icon("cloud-sun", size=24)}</div>'
        '<div><div class="weather-hero-kicker">Prévisions du séjour</div>'
        f'<h2>Météo à {escape(destination.strip() or "votre destination")}</h2>'
        '<p>Anticipez les conditions de chaque journée de votre voyage.</p></div>'
        '<span class="weather-source-badge">Open-Meteo</span>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.caption("Prévisions actualisées via Open-Meteo · cache de 30 minutes.")
    if not destination.strip():
        st.info("La destination n’est pas disponible dans ce programme.")
        return
    if start_date is None:
        start_date = date.today()
        st.info("Aucune date de séjour n’a été précisée : les prévisions affichées commencent aujourd’hui.")
    if start_date < date.today():
        st.info("La date du séjour est passée. Aucune prévision actuelle ne sera présentée comme une météo historique.")
        return
    with st.spinner("Récupération des prévisions météo…"):
        try:
            result = _fetch_forecast(destination.strip(), start_date.isoformat(), days)
        except (requests.RequestException, ValueError, LookupError, KeyError) as exc:
            st.warning(f"Les prévisions météo sont indisponibles pour le moment ({type(exc).__name__}).")
            return
    place = result["place"]
    place_label = ", ".join(
        str(value) for value in (place.get("name"), place.get("country")) if value
    )
    st.markdown(
        '<div class="weather-location">'
        f'{lucide_icon("map-pin", size=14)}'
        f'<span>Prévisions pour <strong>{escape(place_label)}</strong></span>'
        '</div>',
        unsafe_allow_html=True,
    )
    daily = result.get("daily")
    if not daily:
        st.info("Open-Meteo ne propose pas de prévision pour ces dates. Les prévisions sont disponibles au maximum 16 jours à l’avance.")
        return
    dates = daily.get("time") or []
    if len(dates) < days:
        st.info(
            f"Prévisions disponibles pour {len(dates)} jour(s) sur {days}. "
            "Les jours au-delà de l’horizon Open-Meteo ne sont pas estimés."
        )
    columns = st.columns(min(3, max(1, len(dates))), gap="medium")
    for index, day in enumerate(dates):
        code = int((daily.get("weather_code") or [])[index])
        icon_name, tone = _weather_icon(code)
        day_date = date.fromisoformat(day)
        condition = _WEATHER_LABELS.get(code, "Condition non décrite")
        maximum = daily["temperature_2m_max"][index]
        minimum = daily["temperature_2m_min"][index]
        precipitation = daily["precipitation_sum"][index]
        with columns[index % len(columns)]:
            st.markdown(
                '<article class="weather-day-card">'
                '<div class="weather-day-top">'
                f'<div><div class="weather-day-weekday">{escape(_WEEKDAYS_FR[day_date.weekday()])}</div>'
                f'<div class="weather-day-date">{day_date.strftime("%d/%m")}</div></div>'
                f'<div class="weather-icon weather-icon-{tone}">{lucide_icon(icon_name, size=25)}</div>'
                '</div>'
                f'<div class="weather-condition">{escape(condition)}</div>'
                '<div class="weather-temperature">'
                f'<strong>{maximum:g}°</strong><span>max</span>'
                f'<span class="weather-temp-separator">·</span>'
                f'<strong class="weather-temp-min">{minimum:g}°</strong><span>min</span>'
                '</div>'
                '<div class="weather-precipitation">'
                f'{lucide_icon("droplets", size=15)}'
                f'<span>{precipitation:g} mm de précipitations</span>'
                '</div></article>',
                unsafe_allow_html=True,
            )
    st.caption("Source : Open-Meteo (modèle de prévision météorologique). La disponibilité et la précision diminuent avec l’échéance.")
