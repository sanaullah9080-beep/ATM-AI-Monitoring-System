from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator


PositiveComponentId = Annotated[int, Field(strict=True, gt=0)]


class ATMComponentAssignmentSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_ids: list[PositiveComponentId]

    @field_validator("component_ids")
    @classmethod
    def reject_duplicate_component_ids(
        cls,
        component_ids: list[int],
    ) -> list[int]:
        if len(component_ids) != len(set(component_ids)):
            raise ValueError("component_ids must not contain duplicates")
        return component_ids


class ATMComponentResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    component_id: int
    component_name: str
    status: str
    last_updated: datetime


class ATMComponentsResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    atm_id: int
    components: list[ATMComponentResponseSchema]
