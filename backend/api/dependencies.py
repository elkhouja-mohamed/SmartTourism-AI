"""Dépendances FastAPI liées à l'authentification.

L'identité de l'utilisateur est toujours déduite du jeton de session
(HttpOnly cookie ou en-tête `Authorization: Bearer`) et jamais d'un
`user_id` fourni par le frontend.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.database.auth_repository import get_user_by_session_token
from backend.database.models import UserRecord
from backend.database.session import get_db

DbSession = Annotated[Session, Depends(get_db)]


def extract_session_token(request: Request) -> str | None:
    """Extrait le jeton depuis l'en-tête Bearer ou le cookie de session."""
    authorization = request.headers.get("Authorization", "")
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            return token
    cookie_name = get_settings().auth_cookie_name
    token = request.cookies.get(cookie_name)
    return token.strip() if token else None


def get_optional_current_user(
    request: Request,
    db: DbSession,
) -> UserRecord | None:
    """Retourne l'utilisateur authentifié s'il y en a un, sinon None."""
    token = extract_session_token(request)
    if not token:
        return None
    return get_user_by_session_token(db, token)


def get_current_user(
    request: Request,
    db: DbSession,
) -> UserRecord:
    """Exige une session valide et retourne l'utilisateur courant."""
    user = get_optional_current_user(request, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentification requise.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[UserRecord, Depends(get_current_user)]
OptionalCurrentUser = Annotated[
    UserRecord | None, Depends(get_optional_current_user)
]
