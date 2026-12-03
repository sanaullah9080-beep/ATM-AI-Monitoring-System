from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class LoginRequestSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str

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


class LoginResponseSchema(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class CurrentUserResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    full_name: str
    email: str
    role: str
    branch_id: int | None
    is_active: bool
