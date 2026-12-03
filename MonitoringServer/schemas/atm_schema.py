from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.atm_component_schema import PositiveComponentId


class ATMCreateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: int = Field(gt=0, strict=True)
    atm_code: str = Field(min_length=2, max_length=30)
    component_ids: list[PositiveComponentId] = Field(default_factory=list)

    @field_validator("atm_code", mode="before")
    @classmethod
    def strip_atm_code(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("component_ids")
    @classmethod
    def reject_duplicate_component_ids(
        cls,
        component_ids: list[int],
    ) -> list[int]:
        if len(component_ids) != len(set(component_ids)):
            raise ValueError("component_ids must not contain duplicates")
        return component_ids


class ATMUpdateSchema(BaseModel):
    """PUT replaces editable fields; null branch_id clears the branch assignment."""

    model_config = ConfigDict(extra="forbid")

    branch_id: int | None = Field(gt=0, strict=True)
    atm_code: str = Field(min_length=2, max_length=30)

    @field_validator("atm_code", mode="before")
    @classmethod
    def strip_atm_code(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class ATMResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    atm_id: int
    branch_id: int | None
    atm_code: str
    operational_status: str
    last_seen_at: datetime | None
    created_at: datetime
