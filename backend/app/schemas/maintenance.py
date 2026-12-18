"""Blocarile de mentenanta in forma din Swagger (MaintenanceBlockCreate / MaintenanceBlockRead)."""

from datetime import datetime

from pydantic import Field, model_validator

from app.core.clock import as_utc
from app.models.maintenance_block import MaintenanceBlock
from app.schemas.resource import CamelModel


class MaintenanceBlockCreate(CamelModel):
    resource_id: int
    # o ora fara fus orar (ca in exemplul din Swagger) e ora Romaniei
    start: datetime
    end: datetime
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _start_before_end(self):
        if self.start >= self.end:
            raise ValueError("Ora de sfarsit trebuie sa fie dupa ora de inceput")
        return self


class MaintenanceBlockRead(CamelModel):
    id: int
    resource_id: int
    resource_name: str
    start: datetime
    end: datetime
    reason: str | None
    # cate rezervari au fost anulate automat la crearea blocarii
    cancelled_reservations: int = 0


def block_view(block: MaintenanceBlock, resource_name: str) -> MaintenanceBlockRead:
    return MaintenanceBlockRead(
        id=block.id,
        resource_id=block.resource_id,
        resource_name=resource_name,
        start=as_utc(block.start_time),
        end=as_utc(block.end_time),
        reason=block.reason,
    )
