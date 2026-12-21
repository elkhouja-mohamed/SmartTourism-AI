"""Dépôt de persistance des utilisateurs, sessions et historiques."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.security import generate_session_token, hash_session_token
from backend.database.models import (
    UserHistoryRecord,
    UserRecord,
    UserSessionRecord,
    utc_now,
)


def normalize_email(email: str) -> str:
    """Normalise une adresse e-mail pour un stockage/comparaison fiable."""
    return (email or "").strip().lower()


def get_user_by_email(session: Session, email: str) -> UserRecord | None:
    """Retourne l'utilisateur correspondant à l'e-mail (insensible à la casse)."""
    return session.scalar(
        select(UserRecord).where(UserRecord.email == normalize_email(email))
    )


def get_user_by_id(session: Session, user_id: int) -> UserRecord | None:
    """Retourne un utilisateur par identifiant."""
    return session.get(UserRecord, user_id)


def create_user(
    session: Session,
    *,
    first_name: str,
    last_name: str,
    email: str,
    password_hash: str,
) -> UserRecord:
    """Crée un utilisateur (sans commit) et retourne l'enregistrement."""
    user = UserRecord(
        first_name=first_name.strip(),
        last_name=last_name.strip(),
        email=normalize_email(email),
        password_hash=password_hash,
    )
    session.add(user)
    session.flush()
    return user


def create_user_session(
    session: Session,
    user: UserRecord,
    *,
    duration_hours: int | None = None,
) -> tuple[str, datetime]:
    """Crée une session utilisateur et retourne (jeton en clair, expiration)."""
    settings = get_settings()
    hours = duration_hours or settings.auth_session_duration_hours
    token = generate_session_token()
    created_at = utc_now()
    expires_at = created_at + timedelta(hours=hours)

    session.add(
        UserSessionRecord(
            user_id=user.id,
            token_hash=hash_session_token(token),
            created_at=created_at,
            expires_at=expires_at,
        )
    )
    session.flush()
    return token, expires_at


def get_user_by_session_token(session: Session, token: str) -> UserRecord | None:
    """Résout l'utilisateur d'un jeton de session valide (non expiré)."""
    token = (token or "").strip()
    if not token:
        return None
    statement = (
        select(UserRecord)
        .join(UserSessionRecord, UserSessionRecord.user_id == UserRecord.id)
        .where(
            UserSessionRecord.token_hash == hash_session_token(token),
            UserSessionRecord.expires_at > utc_now(),
        )
    )
    return session.scalar(statement)


def revoke_session(session: Session, token: str) -> bool:
    """Supprime une session à partir de son jeton. Retourne True si trouvée."""
    token = (token or "").strip()
    if not token:
        return False
    record = session.scalar(
        select(UserSessionRecord).where(
            UserSessionRecord.token_hash == hash_session_token(token)
        )
    )
    if record is None:
        return False
    session.delete(record)
    session.flush()
    return True


def purge_expired_sessions(session: Session) -> int:
    """Supprime les sessions expirées (sans commit). Retourne le nombre supprimé."""
    expired = session.scalars(
        select(UserSessionRecord).where(UserSessionRecord.expires_at <= utc_now())
    ).all()
    for record in expired:
        session.delete(record)
    if expired:
        session.flush()
    return len(expired)


def add_history_entry(
    session: Session,
    *,
    user_id: int,
    activity_type: str,
    request: str,
    response: str,
    destination: str | None = None,
) -> UserHistoryRecord:
    """Ajoute une interaction à l'historique personnel (sans commit)."""
    entry = UserHistoryRecord(
        user_id=user_id,
        activity_type=(activity_type or "general").strip() or "general",
        destination=(destination or "").strip() or None,
        request=request,
        response=response,
    )
    session.add(entry)
    session.flush()
    return entry


def list_history_entries(
    session: Session,
    user_id: int,
    *,
    limit: int = 100,
) -> list[UserHistoryRecord]:
    """Liste uniquement l'historique appartenant à `user_id`."""
    statement = (
        select(UserHistoryRecord)
        .where(UserHistoryRecord.user_id == user_id)
        .order_by(UserHistoryRecord.created_at.desc(), UserHistoryRecord.id.desc())
        .limit(max(1, min(int(limit), 200)))
    )
    return list(session.scalars(statement).all())


def get_history_entry(
    session: Session,
    user_id: int,
    entry_id: int,
) -> UserHistoryRecord | None:
    """Retourne une entrée d'historique seulement si elle appartient à l'utilisateur."""
    return session.scalar(
        select(UserHistoryRecord).where(
            UserHistoryRecord.id == entry_id,
            UserHistoryRecord.user_id == user_id,
        )
    )


def count_history_entries(
    session: Session,
    user_id: int,
    *,
    activity_type: str | None = None,
) -> int:
    """Compte les interactions de l'utilisateur, éventuellement par type."""
    statement = select(func.count()).select_from(UserHistoryRecord).where(
        UserHistoryRecord.user_id == user_id
    )
    if activity_type:
        statement = statement.where(
            UserHistoryRecord.activity_type == activity_type
        )
    return int(session.scalar(statement) or 0)


def count_distinct_destinations(session: Session, user_id: int) -> int:
    """Compte les destinations distinctes explorées par l'utilisateur."""
    statement = (
        select(func.count(func.distinct(UserHistoryRecord.destination)))
        .select_from(UserHistoryRecord)
        .where(
            UserHistoryRecord.user_id == user_id,
            UserHistoryRecord.destination.is_not(None),
            UserHistoryRecord.destination != "",
        )
    )
    return int(session.scalar(statement) or 0)


def update_user_profile(
    session: Session,
    user: UserRecord,
    *,
    first_name: str | None = None,
    last_name: str | None = None,
    email: str | None = None,
) -> UserRecord:
    """Met à jour les informations personnelles (sans commit)."""
    if first_name is not None:
        user.first_name = first_name.strip()
    if last_name is not None:
        user.last_name = last_name.strip()
    if email is not None:
        user.email = normalize_email(email)
    session.add(user)
    session.flush()
    return user


def update_user_password(
    session: Session,
    user: UserRecord,
    *,
    password_hash: str,
) -> UserRecord:
    """Remplace le hash du mot de passe (sans commit)."""
    user.password_hash = password_hash
    session.add(user)
    session.flush()
    return user

