"""Coechipierii rezervarilor deschise, lista de asteptare si notificarile (schema BD)."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.user import User


class BookingParticipant(Base):
    """Un student alaturat unei rezervari deschise. Cheia (booking_id, user_id) e unica."""

    __tablename__ = "booking_participants"

    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship(lazy="joined")


class WaitlistStatus(StrEnum):
    # valorile din waitlist_status_enum (schema BD)
    WAITING = "Waiting"
    NOTIFIED = "Notified"  # a primit rezervarea / locul in echipa
    EXPIRED = "Expired"  # sarit la promovare (cont blocat sau limita lunara atinsa)


class WaitlistEntry(Base):
    """Un loc in coada pentru un interval ocupat. Pozitia se calculeaza dupa created_at."""

    __tablename__ = "waitlist_entries"
    __table_args__ = (
        Index("idx_waitlist_resource_time", "resource_id", "start_time"),
        # un student apare o singura data in asteptare pentru acelasi interval
        Index(
            "uq_waitlist_waiting",
            "user_id",
            "resource_id",
            "start_time",
            unique=True,
            postgresql_where=text("status = 'Waiting'"),
            sqlite_where=text("status = 'Waiting'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id", ondelete="CASCADE"))
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[WaitlistStatus] = mapped_column(
        Enum(
            WaitlistStatus,
            name="waitlist_status_enum",
            values_callable=lambda e: [m.value for m in e],
        ),
        default=WaitlistStatus.WAITING,
    )
    # setat explicit (nu server_default) ca ordinea FIFO sa fie stabila si in SQLite
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())


class NotificationType(StrEnum):
    # valorile din notification_type_enum (schema BD)
    BOOKING_CONFIRMATION = "BookingConfirmation"
    BOOKING_CANCELLATION = "BookingCancellation"
    WAITLIST_SLOT_FREE = "WaitlistSlotFree"
    LOBBY_UNDERFILLED = "LobbyUnderfilled"
    # IP-62 / IP-18
    BOOKING_REMINDER = "BookingReminder"
    NO_SHOW_RECORDED = "NoShowRecorded"
    # rezervare anulata pentru ca baza a fost blocata pentru mentenanta
    MAINTENANCE_CANCELLATION = "MaintenanceCancellation"


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("idx_notifications_user", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id", ondelete="SET NULL"))
    type: Mapped[NotificationType] = mapped_column(
        Enum(
            NotificationType,
            name="notification_type_enum",
            values_callable=lambda e: [m.value for m in e],
        )
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_sent: Mapped[bool] = mapped_column(default=False)
