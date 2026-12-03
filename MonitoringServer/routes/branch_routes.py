
import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from auth_dependencies import get_authenticated_user, require_ceo_user
from database import get_db
from models.user import User
from schemas.branch_schema import (
    BranchCreateSchema,
    BranchResponseSchema,
    BranchUpdateSchema,
)
from services.branch_service import (
    BranchDeletionConflictError,
    BranchNotFoundError,
    DuplicateBranchCodeError,
    register_branch,
    get_all_branches,
    get_branch_by_id,
    update_branch,
    delete_branch,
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
    db: Session = Depends(get_db),
    _ceo_user: User = Depends(require_ceo_user),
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
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    try:
        branches = get_all_branches(db, user)
        return branches

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve branches"
        )


@router.get(
    "/{branch_id}",
    response_model=BranchResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Branch not found"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def read_branch(
    branch_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    try:
        return get_branch_by_id(branch_id, db, user)
    except BranchNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch not found",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error retrieving branch")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve branch",
        ) from error


@router.put(
    "/{branch_id}",
    response_model=BranchResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Branch not found"},
        status.HTTP_409_CONFLICT: {"description": "Branch code already exists"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def update_branch_endpoint(
    branch_id: int,
    branch_data: BranchUpdateSchema,
    db: Session = Depends(get_db),
    _ceo_user: User = Depends(require_ceo_user),
):
    try:
        return update_branch(branch_id, branch_data, db)
    except BranchNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch not found",
        ) from error
    except DuplicateBranchCodeError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Branch code already exists",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error updating branch")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update branch",
        ) from error


@router.delete(
    "/{branch_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Branch not found"},
        status.HTTP_409_CONFLICT: {
            "description": "Branch is assigned to existing records"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def delete_branch_endpoint(
    branch_id: int,
    db: Session = Depends(get_db),
    _ceo_user: User = Depends(require_ceo_user),
) -> Response:
    try:
        delete_branch(branch_id, db)
    except BranchNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch not found",
        ) from error
    except BranchDeletionConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Branch is assigned to existing ATM or user records",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error deleting branch")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to delete branch",
        ) from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)
