from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.core.deps import AdminUser
from app.db.session import get_db
from app.schemas.maintenance import MaintenanceBlockCreate, MaintenanceBlockRead
from app.services import maintenance_service
from app.services.reservation_service import ReservationError

router = APIRouter(prefix="/maintenance-blocks", tags=["maintenance"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get(
    "",
    response_model=list[MaintenanceBlockRead],
    summary="Lista blocarilor de mentenanta",
    description="Implicit doar blocarile care nu s-au terminat inca.",
)
def list_blocks(
    db: DbSession,
    resource_id: Annotated[int | None, Query(alias="resourceId")] = None,
    include_past: Annotated[bool, Query(alias="includePast")] = False,
):
    return maintenance_service.list_blocks(db, resource_id, include_past)


@router.post(
    "",
    response_model=MaintenanceBlockRead,
    status_code=status.HTTP_201_CREATED,
    summary="Adaugare blocare de mentenanta (doar admin)",
)
def create_block(data: MaintenanceBlockCreate, admin: AdminUser, db: DbSession):
    try:
        return maintenance_service.create_block(db, admin, data)
    except ReservationError as exc:
        raise HTTPException(exc.status_code, exc.message) from None


@router.delete(
    "/{blockId}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Stergere blocare de mentenanta (doar admin)",
)
def delete_block(block_id: Annotated[int, Path(alias="blockId")], _: AdminUser, db: DbSession):
    try:
        maintenance_service.delete_block(db, block_id)
    except ReservationError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
