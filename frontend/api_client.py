"""Client HTTP du frontend Streamlit vers l'API FastAPI."""

import os
from typing import Any

import requests

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
CONNECTION_ERROR_MESSAGE = "Aucune connexion disponible"


class ApiError(Exception):
    """Erreur lisible renvoyée par l'API ou le réseau."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _format_error_response(response: requests.Response) -> str:
    """Transforme une erreur FastAPI en message compréhensible."""
    try:
        payload = response.json()
    except ValueError:
        text = response.text.strip()
        return text or f"Erreur HTTP {response.status_code}"

    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts: list[str] = []
        for item in detail:
            if not isinstance(item, dict):
                continue
            location = [
                str(part)
                for part in (item.get("loc") or [])
                if part not in ("body", "query", "path")
            ]
            field_name = location[-1] if location else "champ"
            message = item.get("msg", "Valeur invalide")
            parts.append(f"{field_name} : {message}")
        if parts:
            return " ; ".join(parts)
    return f"Erreur HTTP {response.status_code}"


def _request(
    method: str,
    path: str,
    *,
    token: str | None = None,
    json: dict[str, Any] | None = None,
    timeout: int = 180,
) -> Any:
    headers: dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = requests.request(
            method,
            f"{API_URL}{path}",
            json=json,
            headers=headers,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        # Ne jamais exposer les détails techniques (URL, hôte, port, errno)
        # dans l'interface : l'utilisateur reçoit un message clair et unique.
        raise ApiError(CONNECTION_ERROR_MESSAGE) from exc

    if response.status_code >= 400:
        raise ApiError(
            _format_error_response(response),
            status_code=response.status_code,
        )
    if response.status_code == 204:
        return None
    try:
        return response.json()
    except ValueError:
        return None


def signup(
    first_name: str,
    last_name: str,
    email: str,
    password: str,
    confirm_password: str,
) -> dict[str, Any]:
    """Crée un compte et ouvre une session."""
    return _request(
        "POST",
        "/api/auth/signup",
        json={
            "first_name": first_name,
            "last_name": last_name,
            "email": email,
            "password": password,
            "confirm_password": confirm_password,
        },
    )


def login(email: str, password: str) -> dict[str, Any]:
    """Connecte un utilisateur existant."""
    return _request(
        "POST",
        "/api/auth/login",
        json={"email": email, "password": password},
    )


def me(token: str) -> dict[str, Any]:
    """Retourne le profil de l'utilisateur connecté."""
    return _request("GET", "/api/auth/me", token=token, timeout=30)


def logout(token: str | None = None) -> dict[str, Any]:
    """Révoque la session côté serveur."""
    return _request("POST", "/api/auth/logout", token=token, timeout=30)


def ask_agent(query: str, token: str | None = None) -> dict[str, Any]:
    """Envoie une demande à l'agent (et alimente l'historique si connecté)."""
    return _request(
        "POST",
        "/api/agent/ask",
        token=token,
        json={"query": query},
    )


def create_conversation(
    token: str,
    title: str | None = None,
) -> dict[str, Any]:
    """Crée une nouvelle conversation pour l'utilisateur connecté."""
    payload = {"title": title} if title else {}
    return _request(
        "POST",
        "/api/conversations",
        token=token,
        json=payload,
        timeout=30,
    )


def get_conversations(token: str, limit: int = 100) -> list[dict[str, Any]]:
    """Retourne les conversations récentes de l'utilisateur connecté."""
    conversations = _request(
        "GET",
        "/api/conversations",
        token=token,
        timeout=30,
    )
    return list(conversations or [])[: max(1, int(limit))]


def get_conversation(token: str, conversation_id: int) -> dict[str, Any]:
    """Retourne une conversation avec ses messages."""
    return _request(
        "GET",
        f"/api/conversations/{int(conversation_id)}",
        token=token,
        timeout=30,
    )


def delete_conversation(token: str, conversation_id: int) -> None:
    """Supprime une conversation appartenant à l'utilisateur connecté."""
    _request(
        "DELETE",
        f"/api/conversations/{int(conversation_id)}",
        token=token,
        timeout=30,
    )


def send_conversation_message(
    token: str,
    conversation_id: int,
    content: str,
) -> dict[str, Any]:
    """Envoie un message à l'agent dans une conversation existante."""
    return _request(
        "POST",
        f"/api/conversations/{int(conversation_id)}/messages",
        token=token,
        json={"content": content},
        timeout=180,
    )


def get_history(token: str, limit: int = 100) -> list[dict[str, Any]]:
    """Retourne l'historique personnel de l'utilisateur connecté."""
    return _request(
        "GET",
        f"/api/history?limit={int(limit)}",
        token=token,
        timeout=30,
    )


def delete_history_item(token: str, entry_id: int) -> None:
    """Supprime une entrée d'historique appartenant à l'utilisateur."""
    _request(
        "DELETE",
        f"/api/history/{int(entry_id)}",
        token=token,
        timeout=30,
    )
