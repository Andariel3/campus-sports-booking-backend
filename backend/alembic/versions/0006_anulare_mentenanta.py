"""Notificarea MaintenanceCancellation: rezervare anulata automat la blocarea pentru mentenanta.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-18
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute(
                "ALTER TYPE notification_type_enum "
                "ADD VALUE IF NOT EXISTS 'MaintenanceCancellation'"
            )


def downgrade() -> None:
    op.execute("DELETE FROM notifications WHERE type = 'MaintenanceCancellation'")
