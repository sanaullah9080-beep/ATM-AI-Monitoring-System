from datetime import datetime
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)


class UserCreateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=12)
    role: Literal["CEO", "MANAGER"]
    branch_id: int | None = Field(default=None, gt=0, strict=True)

    @field_validator("full_name", mode="before")
    @classmethod
    def trim_full_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip().lower()
            if len(value) > 150:
                raise ValueError("email must be at most 150 characters")
            return value
        return value

    @field_validator("email")
    @classmethod
    def enforce_normalized_email_length(cls, value: EmailStr) -> EmailStr:
        if len(value) > 150:
            raise ValueError("email must be at most 150 characters")
        return value

    @field_validator("role", mode="before")
    @classmethod
    def normalize_role(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @model_validator(mode="after")
    def validate_role_branch(self) -> "UserCreateSchema":
        if self.role == "CEO" and self.branch_id is not None:
            raise ValueError("CEO users cannot be assigned to a branch")
        if self.role == "MANAGER" and self.branch_id is None:
            raise ValueError("MANAGER users must be assigned to a branch")
        return self


class UserUpdateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    role: Literal["CEO", "MANAGER"]
    branch_id: int | None = Field(gt=0, strict=True)
    is_active: bool = Field(strict=True)

    @field_validator("full_name", mode="before")
    @classmethod
    def trim_full_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip().lower()
            if len(value) > 150:
                raise ValueError("email must be at most 150 characters")
            return value
        return value

    @field_validator("email")
    @classmethod
    def enforce_normalized_email_length(cls, value: EmailStr) -> EmailStr:
        if len(value) > 150:
            raise ValueError("email must be at most 150 characters")
        return value

    @field_validator("role", mode="before")
    @classmethod
    def normalize_role(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @model_validator(mode="after")
    def validate_role_branch(self) -> "UserUpdateSchema":
        if self.role == "CEO" and self.branch_id is not None:
            raise ValueError("CEO users cannot be assigned to a branch")
        if self.role == "MANAGER" and self.branch_id is None:
            raise ValueError("MANAGER users must be assigned to a branch")
        return self


class UserResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    full_name: str
    email: str
    role: str
    is_active: bool
    created_at: datetime
    branch_id: int | None


class UserDeactivationResponseSchema(BaseModel):
    message: str


class UserPasswordChangeSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password: str = Field(min_length=8)


class UserPasswordChangeResponseSchema(BaseModel):
    message: str
