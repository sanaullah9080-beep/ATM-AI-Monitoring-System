
import logging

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
logger = logging.getLogger(__name__)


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
    except Exception as error:
        logger.exception("Unexpected error registering branch")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to register branch"
        ) from error

    if branch is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Branch code already exists"
        )

    return branch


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
