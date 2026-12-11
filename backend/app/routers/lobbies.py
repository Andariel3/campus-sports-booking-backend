from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import OptionalUser
from app.db.session import get_db
from app.schemas.availability import OpenLobby
from app.services import lobby_service

router = APIRouter(prefix="/lobbies", tags=["lobby"])


@router.get(
    "",
    response_model=list[OpenLobby],
    summary="Meciuri deschise (caut coechipieri)",
    description=(
        "Rezervarile viitoare care inca cauta jucatori, pe toate terenurile sau pe o resursa. "
        "Cu token, isCurrentUserJoined arata daca esti deja in echipa."
    ),
)
def list_open_lobbies(
    db: Annotated[Session, Depends(get_db)],
    user: OptionalUser,
    resource_id: Annotated[int | None, Query(alias="resourceId")] = None,
):
    return lobby_service.list_open_lobbies(db, user, resource_id)
