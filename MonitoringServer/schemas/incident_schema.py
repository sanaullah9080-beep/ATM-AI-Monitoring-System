from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class IncidentATMInfoSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    atm_id: int
    atm_code: str
    branch_id: int | None
    operational_status: str
    last_seen_at: datetime | None


class IncidentBranchInfoSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    branch_id: int
    branch_code: str
    branch_name: str
    city: str
    address: str | None


class IncidentActionCreateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_description: str = Field(min_length=1, max_length=255)

    @field_validator("action_description", mode="before")
    @classmethod
    def trim_action_description(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class IncidentActionResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action_id: int
    incident_id: int
    action_description: str
    action_taken_by: str | None
    action_time: datetime


class IncidentListItemSchema(BaseModel):
    incident_id: int
    atm_id: int
    component_id: int | None
    incident_type: str
    severity: str
    status: str
    detected_at: datetime
    resolved_at: datetime | None
    atm: IncidentATMInfoSchema
    branch: IncidentBranchInfoSchema | None


class IncidentDetailSchema(IncidentListItemSchema):
    actions: list[IncidentActionResponseSchema]
