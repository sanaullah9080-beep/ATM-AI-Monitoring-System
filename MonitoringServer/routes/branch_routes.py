
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from schemas.branch_schema import (
    BranchCreateSchema,
    BranchResponseSchema
)
from services.branch_service import (
    register_branch,
    get_all_branches
)

router = APIRouter()


# POST: Register a new branch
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


# GET: Retrieve all branches
@router.get(
    "/",
    response_model=list[BranchResponseSchema],
    status_code=status.HTTP_200_OK
)
def read_all_branches(
    db: Session = Depends(get_db)
):
    try:
        branches = get_all_branches(db)
        return branches

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve branches"
        )
