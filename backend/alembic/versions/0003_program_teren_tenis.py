"""Programul pentru "Teren Tenis 1" (IP-80).

In 02_seed.sql terenul de tenis nu avea niciun rand in resource_schedules, asa ca orarul
era gol si orice rezervare primea 400. Seed-ul e corectat; migrarea completeaza programul
in bazele de date deja create. Nu face nimic daca resursa lipseste sau are deja program.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RESOURCE_NAME = "Teren Tenis 1"
# day_of_week: 0 = duminica ... 6 = sambata (ca in 02_seed.sql)
SCHEDULE = [(day, "08:00", "21:00") for day in range(1, 6)] + [(6, "09:00", "18:00")]


def upgrade() -> None:
    bind = op.get_bind()
    resource_id = bind.scalar(
        sa.text(
            "SELECT r.id FROM resources r WHERE r.name = :name AND NOT EXISTS "
            "(SELECT 1 FROM resource_schedules s WHERE s.resource_id = r.id)"
        ),
        {"name": RESOURCE_NAME},
    )
    if resource_id is None:
        return
    for day, open_time, close_time in SCHEDULE:
        bind.execute(
            sa.text(
                "INSERT INTO resource_schedules (resource_id, day_of_week, open_time, close_time) "
                "VALUES (:resource_id, :day, CAST(:open_time AS TIME), CAST(:close_time AS TIME))"
            ),
            {
                "resource_id": resource_id,
                "day": day,
                "open_time": open_time,
                "close_time": close_time,
            },
        )


def downgrade() -> None:
    # programul poate fi intre timp modificat de admin; nu il stergem automat
    pass
