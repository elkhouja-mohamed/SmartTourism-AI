"""Configuration centralisée des journaux applicatifs.

- Format lisible par défaut avec l'identifiant de requête.
- Format JSON structuré lorsque ``LOG_JSON=true`` (collecte et agrégation).
- ``diagnose=False`` pour ne jamais journaliser les variables locales.
"""

from __future__ import annotations

import sys

from loguru import logger

from backend.core.config import Settings, get_settings

_CONSOLE_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
    "<level>{level: <8}</level> | "
    "req={extra[request_id]} | "
    "<cyan>{name}:{function}:{line}</cyan> - {message}"
)


def configure_logging(settings: Settings | None = None) -> None:
    """(Re)configure le sink Loguru selon les réglages courants."""
    settings = settings or get_settings()
    level = (settings.log_level or "INFO").upper()
    logger.remove()
    logger.configure(
        patcher=lambda record: record["extra"].setdefault("request_id", "-")
    )
    if settings.log_json:
        logger.add(
            sys.stdout,
            level=level,
            serialize=True,
            backtrace=False,
            diagnose=False,
        )
        return
    logger.add(
        sys.stdout,
        level=level,
        format=_CONSOLE_FORMAT,
        backtrace=False,
        diagnose=False,
        colorize=False,
    )
