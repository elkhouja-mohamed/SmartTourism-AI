"""Configuration centralisée de l'application.

Toutes les variables d'environnement sont lues depuis le fichier .env
à la racine du projet et exposées via un objet `Settings` typé.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Paramètres de l'application Smart Tourism AI."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "Smart Tourism AI"
    app_env: str = "development"
    debug: bool = False

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # Observabilité et protection de l'API
    log_level: str = "INFO"
    log_json: bool = False
    rate_limit_enabled: bool = True
    rate_limit_requests: int = 120
    rate_limit_window_seconds: int = 60

    # Google Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_temperature: float = 0.2

    # Recherche Web touristique (facultative, OSM reste la source géographique).
    tavily_api_key: str = ""
    tavily_enabled: bool = True
    tavily_timeout_seconds: float = 12.0
    tavily_cache_ttl_seconds: int = 6 * 60 * 60
    tavily_max_results: int = 8
    tavily_search_depth: str = "basic"

    # Authentification et sessions
    auth_session_duration_hours: int = 24
    auth_cookie_name: str = "smart_tourism_session"
    auth_cookie_secure: bool = False

    # Sources de données touristiques
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    nominatim_user_agent: str = "SmartTourismAI/0.1 (educational project)"
    http_timeout_seconds: float = 15.0
    overpass_enabled: bool = True
    overpass_timeout_seconds: float = 5.0
    overpass_radius_meters: int = 3000
    tourism_max_radius_meters: int = 15000

    # Itinéraires réels (routage OSRM/OpenStreetMap) et mode de déplacement
    routing_enabled: bool = True
    routing_car_url: str = "https://router.project-osrm.org"
    routing_foot_url: str = "https://routing.openstreetmap.de/routed-foot"
    routing_bike_url: str = "https://routing.openstreetmap.de/routed-bike"
    routing_timeout_seconds: float = 4.0
    routing_cache_ttl_seconds: int = 6 * 60 * 60
    routing_cooldown_seconds: float = 60.0
    default_travel_mode: str = "foot"

    # Connecteurs tarifaires officiels (flux JSON/CSV ou sites officiels)
    official_tariffs_enabled: bool = True
    official_tariff_feeds: str = ""
    official_tariff_api_key: str = ""
    official_tariff_timeout_seconds: float = 4.0
    official_tariff_cache_ttl_seconds: int = 6 * 60 * 60
    official_tariff_max_lookups: int = 4

    # Fournisseurs commerciaux indépendants de Gemini (facultatifs).
    amadeus_api_key: str = ""
    amadeus_api_secret: str = ""
    amadeus_environment: str = "test"
    openexchangerates_app_id: str = ""

    # Base de données (préparée pour les étapes suivantes)
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "smart_tourism"
    db_user: str = "postgres"
    db_password: str = ""
    database_url: str = ""

    @property
    def gemini_configured(self) -> bool:
        """Indique si une clé Gemini non vide est disponible."""
        return bool(self.gemini_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    """Retourne l'instance unique des paramètres (mise en cache)."""
    return Settings()
