"""Routes FastAPI d'inscription, de connexion et de déconnexion."""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError

from backend.api.dependencies import CurrentUser, DbSession, extract_session_token
from backend.core.config import Settings, get_settings
from backend.core.security import hash_password, verify_password
from backend.database.auth_repository import (
    create_user,
    create_user_session,
    get_user_by_email,
    normalize_email,
    purge_expired_sessions,
    revoke_session,
    update_user_password,
    update_user_profile,
)
from backend.database.models import UserRecord, utc_now
from backend.schemas.auth import (
    AuthResponse,
    LoginRequest,
    LogoutResponse,
    PasswordChangeRequest,
    PasswordChangeResponse,
    ProfileUpdateRequest,
    ProfileUpdateResponse,
    SignUpRequest,
    UserResponse,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Hachage factice utilisé pour un temps de réponse comparable lorsque
# l'adresse e-mail est inconnue (limite l'énumération des comptes).
_DUMMY_PASSWORD_HASH = hash_password("smart-tourism-timing-protection")


def _cookie_secure(settings: Settings) -> bool:
    """Force le drapeau Secure en production, même si la variable est false."""
    return bool(settings.auth_cookie_secure) or (
        settings.app_env.strip().lower() in {"production", "prod"}
    )


def _set_session_cookie(response: Response, token: str, expires_at: datetime) -> None:
    """Pose le cookie HttpOnly de session (Secure en production)."""
    settings = get_settings()
    max_age = max(0, int((expires_at - utc_now()).total_seconds()))
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=_cookie_secure(settings),
        samesite="lax",
        path="/",
    )


def _auth_response(
    user: UserRecord,
    token: str,
    expires_at: datetime,
) -> AuthResponse:
    return AuthResponse(
        user=UserResponse.model_validate(user),
        access_token=token,
        expires_at=expires_at,
    )


@router.post(
    "/signup",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
def signup(
    payload: SignUpRequest,
    response: Response,
    db: DbSession,
) -> AuthResponse:
    """Crée un compte unique et ouvre immédiatement une session."""
    email = normalize_email(str(payload.email))
    if get_user_by_email(db, email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Un compte existe déjà avec cette adresse e-mail.",
        )

    password_hash = hash_password(payload.password)
    try:
        purge_expired_sessions(db)
        user = create_user(
            db,
            first_name=payload.first_name,
            last_name=payload.last_name,
            email=email,
            password_hash=password_hash,
        )
        token, expires_at = create_user_session(db, user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Un compte existe déjà avec cette adresse e-mail.",
        ) from exc

    _set_session_cookie(response, token, expires_at)
    return _auth_response(user, token, expires_at)


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    response: Response,
    db: DbSession,
) -> AuthResponse:
    """Vérifie les identifiants et crée une session sécurisée."""
    email = normalize_email(str(payload.email))
    user = get_user_by_email(db, email)

    if user is None:
        # Même coût de calcul qu'une vérification réelle.
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou mot de passe incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou mot de passe incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    purge_expired_sessions(db)
    token, expires_at = create_user_session(db, user)
    db.commit()

    _set_session_cookie(response, token, expires_at)
    return _auth_response(user, token, expires_at)


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    response: Response,
    db: DbSession,
) -> LogoutResponse:
    """Révoque la session courante et supprime le cookie."""
    token = extract_session_token(request)
    if token:
        revoke_session(db, token)
        db.commit()

    settings = get_settings()
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        httponly=True,
        secure=_cookie_secure(settings),
        samesite="lax",
    )
    return LogoutResponse(message="Vous êtes déconnecté.")


@router.get("/me", response_model=UserResponse)
def me(current_user: CurrentUser) -> UserRecord:
    """Retourne le profil de l'utilisateur authentifié."""
    return current_user


@router.patch(
    "/me",
    response_model=ProfileUpdateResponse,
    summary="Mettre à jour son profil",
)
def update_me(
    payload: ProfileUpdateRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> ProfileUpdateResponse:
    """Met à jour le prénom, le nom ou l'adresse e-mail de l'utilisateur."""
    email = (
        normalize_email(str(payload.email))
        if payload.email is not None
        else None
    )
    if email is not None and email != current_user.email:
        existing = get_user_by_email(db, email)
        if existing is not None and existing.id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Un compte existe déjà avec cette adresse e-mail.",
            )

    try:
        update_user_profile(
            db,
            current_user,
            first_name=payload.first_name,
            last_name=payload.last_name,
            email=email,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Un compte existe déjà avec cette adresse e-mail.",
        ) from exc

    db.refresh(current_user)
    return ProfileUpdateResponse(
        message="Profil mis à jour.",
        user=UserResponse.model_validate(current_user),
    )


@router.post(
    "/change-password",
    response_model=PasswordChangeResponse,
    summary="Changer son mot de passe",
)
def change_password(
    payload: PasswordChangeRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> PasswordChangeResponse:
    """Vérifie l'ancien mot de passe puis enregistre le nouveau."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Le mot de passe actuel est incorrect.",
        )

    update_user_password(
        db,
        current_user,
        password_hash=hash_password(payload.new_password),
    )
    db.commit()
    return PasswordChangeResponse(message="Mot de passe mis à jour.")
