"""Rezervari deschise (OpenLobby) si lista de asteptare (IP-16).

- booking_status_enum primeste 'OpenLobby'
- notification_type_enum primeste 'LobbyUnderfilled'
- waitlist_entries: user_id / resource_id obligatorii si un index unic partial, ca un student
  sa nu fie de doua ori in asteptare pentru acelasi interval

Tabelele booking_participants, waitlist_entries si notifications exista deja din 01_schema.sql.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        # ADD VALUE nu poate fi folosit in aceeasi tranzactie in care e adaugat
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE booking_status_enum ADD VALUE IF NOT EXISTS 'OpenLobby'")
            op.execute(
                "ALTER TYPE notification_type_enum ADD VALUE IF NOT EXISTS 'LobbyUnderfilled'"
            )
        op.execute("DELETE FROM waitlist_entries WHERE user_id IS NULL OR resource_id IS NULL")
        op.alter_column("waitlist_entries", "user_id", nullable=False)
        op.alter_column("waitlist_entries", "resource_id", nullable=False)

    op.create_index(
        "uq_waitlist_waiting",
        "waitlist_entries",
        ["user_id", "resource_id", "start_time"],
        unique=True,
        postgresql_where=sa.text("status = 'Waiting'"),
        sqlite_where=sa.text("status = 'Waiting'"),
    )


def downgrade() -> None:
    op.drop_index("uq_waitlist_waiting", table_name="waitlist_entries")
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column("waitlist_entries", "user_id", nullable=True)
        op.alter_column("waitlist_entries", "resource_id", nullable=True)
        # postgres nu poate sterge valori dintr-un ENUM; 'OpenLobby' si 'LobbyUnderfilled' raman.
        # Rezervarile deschise devin rezervari obisnuite ca aplicatia veche sa le inteleaga.
        op.execute(
            "UPDATE bookings SET status = 'Confirmed', is_open = FALSE WHERE status = 'OpenLobby'"
        )
