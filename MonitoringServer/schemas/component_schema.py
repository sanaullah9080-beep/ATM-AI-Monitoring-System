from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ComponentCreateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_name: str = Field(strict=True, min_length=1, max_length=50)

    @field_validator("component_name", mode="before")
    @classmethod
    def normalize_component_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value


class ComponentResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    component_id: int
    component_name: str
