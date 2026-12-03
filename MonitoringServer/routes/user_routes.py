import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from auth_dependencies import get_authenticated_user, require_ceo_user
from database import get_db
from models.user import User
from schemas.user_schema import (
    UserCreateSchema,
    UserDeactivationResponseSchema,
    UserPasswordChangeResponseSchema,
    UserPasswordChangeSchema,
    UserResponseSchema,
    UserUpdateSchema,
)
from services.user_service import (
    DuplicateUserEmailError,
    IncorrectCurrentPasswordError,
    SamePasswordError,
    UserBranchNotFoundError,
    UserNotFoundError,
    change_user_password,
    create_user,
    deactivate_user,
    get_all_users,
    get_user_by_id,
    update_user,
)

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/",
    response_model=UserResponseSchema,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Branch not found"},
        status.HTTP_409_CONFLICT: {"description": "Email already exists"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def create_user_endpoint(
    user_data: UserCreateSchema,
    db: Session = Depends(get_db),
    _ceo_user: User = Depends(require_ceo_user),
):
    try:
        return create_user(user_data, db)
    except UserBranchNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch not found",
        ) from error
    except DuplicateUserEmailError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already exists",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error creating user")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create user",
        ) from error


@router.get(
    "/",
    response_model=list[UserResponseSchema],
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def read_all_users(
    role: Literal["CEO", "MANAGER"] | None = None,
    is_active: bool | None = None,
    branch_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_authenticated_user),
):
    try:
        return get_all_users(
            db,
            current_user,
            role=role,
            is_active=is_active,
            branch_id=branch_id,
            limit=limit,
            offset=offset,
        )
    except Exception as error:
        logger.exception("Unexpected error retrieving users")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve users",
        ) from error


@router.get(
    "/{user_id}",
    response_model=UserResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "User not found"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def read_user(
    user_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_authenticated_user),
):
    try:
        return get_user_by_id(user_id, db, current_user)
    except UserNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error retrieving user")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve user",
        ) from error


@router.put(
    "/{user_id}",
    response_model=UserResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "User not found"},
        status.HTTP_409_CONFLICT: {"description": "Email already exists"},
        422: {
            "description": "Invalid user data or branch"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def update_user_endpoint(
    user_id: int = Path(gt=0),
    *,
    user_data: UserUpdateSchema,
    db: Session = Depends(get_db),
    _ceo_user: User = Depends(require_ceo_user),
):
    try:
        return update_user(user_id, user_data, db)
    except UserNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        ) from error
    except UserBranchNotFoundError as error:
        raise HTTPException(
            status_code=422,
            detail="Branch not found",
        ) from error
    except DuplicateUserEmailError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already exists",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error updating user")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update user",
        ) from error


@router.delete(
    "/{user_id}",
    response_model=UserDeactivationResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "User not found"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def deactivate_user_endpoint(
    user_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    _ceo_user: User = Depends(require_ceo_user),
):
    try:
        deactivate_user(user_id, db)
        return {"message": "User account deactivated successfully"}
    except UserNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error deactivating user")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to deactivate user",
        ) from error


@router.put(
    "/{user_id}/password",
    response_model=UserPasswordChangeResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {
            "description": "Current password is incorrect"
        },
        status.HTTP_404_NOT_FOUND: {"description": "User not found"},
        422: {"description": "Invalid password data"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def change_password_endpoint(
    user_id: int = Path(gt=0),
    *,
    password_data: UserPasswordChangeSchema,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_authenticated_user),
):
    if user_id != current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only change your own password",
        )

    try:
        change_user_password(
            user_id,
            password_data.current_password,
            password_data.new_password,
            db,
        )
        return {"message": "Password changed successfully"}
    except UserNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        ) from error
    except IncorrectCurrentPasswordError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        ) from error
    except SamePasswordError as error:
        raise HTTPException(
            status_code=422,
            detail="New password must differ from the current password",
        ) from error
    except Exception as error:
        logger.error(
            "Unexpected error changing user password (%s)",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to change password",
        ) from error
