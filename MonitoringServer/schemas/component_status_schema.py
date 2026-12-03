from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.atm_component_schema import PositiveComponentId


class ComponentStatusUpdateItemSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_id: PositiveComponentId
    status: str = Field(strict=True, min_length=1, max_length=30)

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value


class ComponentStatusBatchSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statuses: list[ComponentStatusUpdateItemSchema] = Field(min_length=1)

    @field_validator("statuses")
    @classmethod
    def reject_duplicate_component_ids(
        cls,
        statuses: list[ComponentStatusUpdateItemSchema],
    ) -> list[ComponentStatusUpdateItemSchema]:
        component_ids = [item.component_id for item in statuses]
        if len(component_ids) != len(set(component_ids)):
            raise ValueError("statuses must not contain duplicate component IDs")
        return statuses


class ComponentStatusUpdateResponseSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    atm_id: int
    processed_count: int
    changed_count: int
    unchanged_count: int
    message: str


class ComponentStatusHistoryItemSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    history_id: int
    atm_id: int
    component_id: int
    component_name: str
    status: str
    recorded_at: datetime
