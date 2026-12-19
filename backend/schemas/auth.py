"""Schémas Pydantic d'authentification et d'historique utilisateur."""

from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)


class SignUpRequest(BaseModel):
    """Données de création de compte."""

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=1, max_length=128)

    @field_validator("first_name", "last_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Ce champ ne peut pas être vide.")
        return cleaned

    @model_validator(mode="after")
    def passwords_must_match(self) -> "SignUpRequest":
        if self.password != self.confirm_password:
            raise ValueError("Les mots de passe ne correspondent pas.")
        return self


class LoginRequest(BaseModel):
    """Identifiants de connexion."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    """Informations publiques d'un utilisateur (jamais le mot de passe)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    email: str
    created_at: datetime


class AuthResponse(BaseModel):
    """Réponse après inscription ou connexion réussie."""

    user: UserResponse
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class LogoutResponse(BaseModel):
    """Confirmation de déconnexion."""

    message: str


class HistoryItemResponse(BaseModel):
    """Interaction sauvegardée dans l'historique personnel."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    activity_type: str
    destination: str | None = None
    request: str
    response: str
    created_at: datetime
