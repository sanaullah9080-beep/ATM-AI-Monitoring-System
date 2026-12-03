from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BranchCreateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_code: str = Field(
        min_length=2,
        max_length=20
    )

    branch_name: str = Field(
        min_length=2,
        max_length=100
    )

    city: str = Field(
        min_length=2,
        max_length=60
    )

    address: str | None = Field(
        default=None,
        max_length=255
    )

    @field_validator("address", mode="before")
    @classmethod
    def normalize_address(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class BranchUpdateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_code: str = Field(
        min_length=2,
        max_length=20
    )

    branch_name: str = Field(
        min_length=2,
        max_length=100
    )

    city: str = Field(
        min_length=2,
        max_length=60
    )

    address: str | None = Field(
        max_length=255
    )

    @field_validator("branch_code", "branch_name", "city", mode="before")
    @classmethod
    def trim_required_strings(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("address", mode="before")
    @classmethod
    def normalize_address(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class BranchResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    branch_id: int
    branch_code: str
    branch_name: str
    city: str
    address: str | None
    