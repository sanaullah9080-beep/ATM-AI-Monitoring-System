from pydantic import BaseModel, Field


class BranchCreateSchema(BaseModel):

    branch_code: str = Field(
        min_length=2,
        max_length=30
    )

    branch_name: str = Field(
        min_length=2,
        max_length=100
    )

    city: str = Field(
        min_length=2,
        max_length=100
    )

    address: str | None = Field(
        default=None,
        max_length=255
    )


class BranchResponseSchema(BaseModel):

    branch_id: int
    branch_code: str
    branch_name: str
    city: str
    address: str | None
    