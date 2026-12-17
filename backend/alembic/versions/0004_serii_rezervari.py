"""Rezervari recurente saptamanale (IP-70): coloana bookings.series_id.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("bookings", sa.Column("series_id", sa.String(length=36), nullable=True))
    op.create_index("ix_bookings_series_id", "bookings", ["series_id"])


def downgrade() -> None:
    op.drop_index("ix_bookings_series_id", table_name="bookings")
    op.drop_column("bookings", "series_id")
