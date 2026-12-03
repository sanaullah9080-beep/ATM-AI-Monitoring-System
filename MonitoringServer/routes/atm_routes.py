import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from auth_dependencies import get_authenticated_user, require_ceo_user
from database import get_db
from models.user import User
from schemas.atm_schema import (
    ATMCreateSchema,
    ATMResponseSchema,
    ATMUpdateSchema,
)
from services.atm_service import (
    ATMDeletionConflictError,
    ATMNotFoundError,
    BranchNotFoundError,
    DuplicateATMCodeError,
    InvalidComponentIDsError,
    delete_atm,
    get_atm_by_id,
    get_all_atms,
    register_atm,
    update_atm,
)

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/",
    response_model=ATMResponseSchema,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Branch not found"},
        status.HTTP_409_CONFLICT: {"description": "ATM code already exists"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def create_atm(
    atm_data: ATMCreateSchema,
    db: Session = Depends(get_db),
    _ceo_user: User = Depends(require_ceo_user),
):
    try:
        return register_atm(atm_data, db)
    except BranchNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch not found",
        ) from error
    except DuplicateATMCodeError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ATM code already exists",
        ) from error
    except InvalidComponentIDsError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error
    except Exception as error:
        logger.exception("Unexpected error registering ATM")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to register ATM",
        ) from error


@router.get(
    "/",
    response_model=list[ATMResponseSchema],
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def read_all_atms(
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    try:
        return get_all_atms(db, user)
    except Exception as error:
        logger.exception("Unexpected error retrieving ATMs")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve ATMs",
        ) from error


@router.get(
    "/{atm_id}",
    response_model=ATMResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "ATM not found"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def read_atm(
    atm_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    try:
        return get_atm_by_id(atm_id, db, user)
    except ATMNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ATM not found",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error retrieving ATM")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve ATM",
        ) from error


@router.put(
    "/{atm_id}",
    response_model=ATMResponseSchema,
    status_code=status.HTTP_200_OK,
    description=(
        "Replace the ATM's editable fields. Both branch_id and atm_code are "
        "required; branch_id may be null to clear the branch assignment."
    ),
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "ATM or requested branch not found"
        },
        status.HTTP_409_CONFLICT: {"description": "ATM code already exists"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def update_atm_endpoint(
    atm_id: int,
    atm_data: ATMUpdateSchema,
    db: Session = Depends(get_db),
    _ceo_user: User = Depends(require_ceo_user),
):
    try:
        return update_atm(atm_id, atm_data, db)
    except ATMNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ATM not found",
        ) from error
    except BranchNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch not found",
        ) from error
    except DuplicateATMCodeError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ATM code already exists",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error updating ATM")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update ATM",
        ) from error


@router.delete(
    "/{atm_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "ATM not found"},
        status.HTTP_409_CONFLICT: {
            "description": "ATM is referenced by related records"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def delete_atm_endpoint(
    atm_id: int,
    db: Session = Depends(get_db),
    _ceo_user: User = Depends(require_ceo_user),
) -> Response:
    try:
        delete_atm(atm_id, db)
    except ATMNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ATM not found",
        ) from error
    except ATMDeletionConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ATM is referenced by related records",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error deleting ATM")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to delete ATM",
        ) from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)
