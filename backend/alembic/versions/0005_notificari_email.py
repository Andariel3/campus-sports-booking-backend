"""Notificari pe email (IP-18, IP-62): tipurile BookingReminder si NoShowRecorded.

Notificarile create inainte de trimiterea pe email se marcheaza trimise, ca primul ciclu
al schedulerului sa nu trimita emailuri vechi.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-17
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        # ADD VALUE nu poate fi folosit in aceeasi tranzactie in care e adaugat
        with op.get_context().autocommit_block():
            op.execute(
                "ALTER TYPE notification_type_enum ADD VALUE IF NOT EXISTS 'BookingReminder'"
            )
            op.execute("ALTER TYPE notification_type_enum ADD VALUE IF NOT EXISTS 'NoShowRecorded'")
    op.execute(
        "UPDATE notifications SET is_sent = TRUE, sent_at = CURRENT_TIMESTAMP WHERE is_sent = FALSE"
    )


def downgrade() -> None:
    # postgres nu poate sterge valori dintr-un ENUM; notificarile noi se sterg
    op.execute("DELETE FROM notifications WHERE type IN ('BookingReminder', 'NoShowRecorded')")
