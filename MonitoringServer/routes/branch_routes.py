
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from schemas.branch_schema import (
    BranchCreateSchema,
    BranchResponseSchema
)
from services.branch_service import register_branch


router = APIRouter()


@router.post(
    "/",
    response_model=BranchResponseSchema,
    status_code=status.HTTP_201_CREATED
)
def create_branch(
    branch_data: BranchCreateSchema,
    db: Session = Depends(get_db)
):

    try:
        branch = register_branch(branch_data, db)

        if branch is None:
            raise HTTPException(
                status_code=409,
                detail="Branch code already exists"
            )

        return branch

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Unable to register branch"
        )
