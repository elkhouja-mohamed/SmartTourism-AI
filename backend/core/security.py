"""Sécurité des mots de passe et des jetons de session.

Les mots de passe sont hachés avec Argon2id (jamais stockés en clair).
Les jetons de session sont des chaînes aléatoires opaques ; seule leur
empreinte SHA-256 est enregistrée en base de données.
"""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Retourne un hachage Argon2id du mot de passe."""
    if not password:
        raise ValueError("Le mot de passe ne peut pas être vide.")
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Vérifie un mot de passe contre son hachage Argon2."""
    if not password or not password_hash:
        return False
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def generate_session_token() -> str:
    """Génère un jeton de session opaque et imprévisible."""
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    """Retourne l'empreinte SHA-256 d'un jeton de session."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
