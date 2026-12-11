from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser
from app.db.session import get_db
from app.schemas.lobby import WaitlistJoin, WaitlistRead
from app.services import waitlist_service
from app.services.reservation_service import ReservationError

router = APIRouter(prefix="/waitlist", tags=["waitlist"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/join",
    response_model=WaitlistRead,
    status_code=status.HTTP_201_CREATED,
    summary="Intrare pe lista de asteptare",
    description=(
        "Pentru un interval ocupat complet (identificat prin rezervarea care il ocupa). "
        "Cand intervalul se elibereaza, primul din coada primeste automat rezervarea. "
        "409 daca utilizatorul e deja in coada sau face parte din rezervare."
    ),
)
def join(data: WaitlistJoin, user: CurrentUser, db: DbSession):
    try:
        return waitlist_service.join(db, user, data.reservation_id)
    except ReservationError as exc:
        raise HTTPException(exc.status_code, exc.message) from None


@router.delete("/leave", response_model=WaitlistRead, summary="Iesire de pe lista de asteptare")
def leave(
    user: CurrentUser,
    db: DbSession,
    reservation_id: Annotated[int, Query(alias="reservationId")],
):
    try:
        return waitlist_service.leave(db, user, reservation_id)
    except ReservationError as exc:
        raise HTTPException(exc.status_code, exc.message) from None


@router.get(
    "/{reservationId}",
    response_model=WaitlistRead,
    summary="Lista de asteptare a unui interval",
    description="Cati asteapta si pozitia utilizatorului curent (null daca nu e in coada).",
)
def get_waitlist(
    reservation_id: Annotated[int, Path(alias="reservationId")], user: CurrentUser, db: DbSession
):
    try:
        return waitlist_service.info(db, user, reservation_id)
    except ReservationError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
