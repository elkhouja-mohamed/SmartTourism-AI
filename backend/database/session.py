"""Connexion, sessions et initialisation de la base de données locale.

L'URL de connexion peut être fournie de deux façons :
- `DATABASE_URL` si elle est valide ;
- sinon reconstruction à partir de `DB_HOST`, `DB_PORT`, `DB_NAME`,
  `DB_USER` et `DB_PASSWORD`.

La reconstruction est nécessaire lorsque le mot de passe contient des
caractères spéciaux (`@`, `:`, `/`) non encodés dans `DATABASE_URL`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from loguru import logger
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.core.config import Settings, get_settings
from backend.database.models import Base


def _netloc(raw_url: str) -> str:
    """Retourne la partie autorité d'une URL (entre `://` et le premier `/`)."""
    if "://" not in raw_url:
        return ""
    return raw_url.split("://", 1)[1].split("/", 1)[0]


def build_database_url(settings: Settings | None = None) -> str:
    """Construit une URL SQLAlchemy fiable à partir de la configuration."""
    settings = settings or get_settings()
    raw_url = (settings.database_url or "").strip()

    if raw_url:
        # SQLite est accepté tel quel (utile pour les tests et le développement).
        if raw_url.startswith("sqlite"):
            return raw_url
        # Un mot de passe non encodé contenant '@' produit plusieurs '@'
        # dans l'autorité : l'URL n'est alors pas fiable, on la reconstruit.
        if _netloc(raw_url).count("@") <= 1:
            try:
                make_url(raw_url)
            except Exception as exc:  # noqa: BLE001 - URL invalide, on reconstruit
                logger.debug("DATABASE_URL invalide, reconstruction: {}", exc)
            else:
                return raw_url

    return URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        password=settings.db_password or None,
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    ).render_as_string(hide_password=False)


def create_engine_for_url(database_url: str, *, echo: bool = False) -> Engine:
    """Crée un moteur SQLAlchemy adapté à PostgreSQL ou SQLite."""
    if database_url.startswith("sqlite"):
        connect_args: dict[str, object] = {"check_same_thread": False}
        options: dict[str, object] = {}
        if ":memory:" in database_url:
            options["poolclass"] = StaticPool
        return create_engine(
            database_url,
            echo=echo,
            future=True,
            connect_args=connect_args,
            **options,
        )

    return create_engine(
        database_url,
        echo=echo,
        future=True,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )


@lru_cache
def get_engine() -> Engine:
    """Retourne le moteur SQLAlchemy partagé de l'application."""
    return create_engine_for_url(build_database_url())


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    """Retourne la fabrique de sessions partagée."""
    return sessionmaker(bind=get_engine(), expire_on_commit=False, future=True)


def build_session_factory(
    database_url: str | None = None,
    *,
    engine: Engine | None = None,
) -> sessionmaker[Session]:
    """Crée une fabrique de sessions indépendante (tests, scripts)."""
    bound_engine = engine or create_engine_for_url(
        database_url or build_database_url()
    )
    return sessionmaker(bind=bound_engine, expire_on_commit=False, future=True)


def init_db(engine: Engine | None = None) -> None:
    """Crée les tables manquantes dans la base locale."""
    Base.metadata.create_all(bind=engine or get_engine())


def reset_engine_cache() -> None:
    """Vide le cache des moteurs/sessions (utile pour les tests)."""
    get_engine.cache_clear()
    get_session_factory.cache_clear()


@contextmanager
def session_scope(
    session_factory: sessionmaker[Session] | None = None,
) -> Iterator[Session]:
    """Ouvre une session transactionnelle avec commit/rollback automatique."""
    factory = session_factory or get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """Dépendance FastAPI fournissant une session par requête HTTP."""
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
