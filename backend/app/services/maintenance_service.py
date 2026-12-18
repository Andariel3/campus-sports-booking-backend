"""Blocarea unor intervale pentru mentenanta (IP-79).

Rezervarile si orarul (availability) tin deja cont de tabela maintenance_blocks;
aici sunt doar operatiile adminului: listare, adaugare, stergere. Rezervarile care cad in
intervalul blocat se anuleaza automat si fiecare participant primeste o notificare (email).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import as_utc, now
from app.models.lobby import Notification, NotificationType
from app.models.maintenance_block import MaintenanceBlock
from app.models.reservation import Reservation, ReservationStatus
from app.models.resource import Resource
from app.models.user import User
from app.schemas.maintenance import MaintenanceBlockCreate, MaintenanceBlockRead, block_view
from app.schemas.reservation import to_utc
from app.services.availability_service import overlapping_blocks, overlapping_reservations
from app.services.reservation_service import InvalidInterval, NotFound, SlotTaken


def list_blocks(
    db: Session, resource_id: int | None = None, include_past: bool = False
) -> list[MaintenanceBlockRead]:
    query = (
        select(MaintenanceBlock, Resource.name)
        .join(Resource, Resource.id == MaintenanceBlock.resource_id)
        .order_by(MaintenanceBlock.start_time)
    )
    if resource_id is not None:
        query = query.where(MaintenanceBlock.resource_id == resource_id)
    if not include_past:
        query = query.where(MaintenanceBlock.end_time > now())
    return [block_view(block, name) for block, name in db.execute(query)]


def create_block(db: Session, admin: User, data: MaintenanceBlockCreate) -> MaintenanceBlockRead:
    start, end = to_utc(data.start), to_utc(data.end)
    resource = db.get(Resource, data.resource_id)
    if resource is None:
        raise NotFound(f"Resursa {data.resource_id} nu exista")
    if end <= now():
        raise InvalidInterval("Nu se poate bloca un interval din trecut")
    if overlapping_blocks(db, resource.id, start, end):
        raise SlotTaken("Intervalul se suprapune cu o alta blocare de mentenanta")

    block = MaintenanceBlock(
        resource_id=resource.id,
        admin_id=admin.id,
        start_time=start,
        end_time=end,
        reason=(data.reason or "").strip() or None,
    )
    db.add(block)
    cancelled = [
        _cancel_for_maintenance(db, admin, reservation)
        for reservation in overlapping_reservations(db, resource.id, start, end)
        if as_utc(reservation.end_time) > now()
    ]
    db.commit()
    view = block_view(block, resource.name)
    view.cancelled_reservations = len(cancelled)
    return view


def _cancel_for_maintenance(db: Session, admin: User, reservation: Reservation) -> Reservation:
    reservation.status = ReservationStatus.CANCELLED
    reservation.cancelled_at = now()
    reservation.cancelled_by_id = admin.id
    people = {reservation.user_id} | {p.user_id for p in reservation.participants}
    for user_id in sorted(people):
        db.add(
            Notification(
                user_id=user_id,
                booking_id=reservation.id,
                type=NotificationType.MAINTENANCE_CANCELLATION,
            )
        )
    return reservation


def delete_block(db: Session, block_id: int) -> None:
    block = db.get(MaintenanceBlock, block_id)
    if block is None:
        raise NotFound(f"Blocarea {block_id} nu exista")
    db.delete(block)
    db.commit()
