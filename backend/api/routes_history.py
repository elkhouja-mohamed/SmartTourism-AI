"""Routes FastAPI de l'historique personnel de l'utilisateur connecté."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status

from backend.api.dependencies import CurrentUser, DbSession
from backend.database.auth_repository import get_history_entry, list_history_entries
from backend.database.models import UserHistoryRecord
from backend.schemas.auth import HistoryItemResponse

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("", response_model=list[HistoryItemResponse])
def read_history(
    current_user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[UserHistoryRecord]:
    """Retourne uniquement l'historique de l'utilisateur authentifié."""
    return list_history_entries(db, current_user.id, limit=limit)


@router.get("/{entry_id}", response_model=HistoryItemResponse)
def read_history_entry(
    entry_id: int,
    current_user: CurrentUser,
    db: DbSession,
) -> UserHistoryRecord:
    """Retourne une entrée appartenant à l'utilisateur, sinon 404."""
    entry = get_history_entry(db, current_user.id, entry_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Élément d'historique introuvable.",
        )
    return entry


@router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_history_entry(
    entry_id: int,
    current_user: CurrentUser,
    db: DbSession,
) -> Response:
    """Supprime une entrée appartenant uniquement à l'utilisateur connecté."""
    entry = get_history_entry(db, current_user.id, entry_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Élément d'historique introuvable.",
        )
    db.delete(entry)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
