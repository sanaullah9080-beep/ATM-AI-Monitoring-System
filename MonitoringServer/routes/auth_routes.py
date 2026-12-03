import logging

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from database import get_db
from schemas.auth_schema import (
    CurrentUserResponseSchema,
    LoginRequestSchema,
    LoginResponseSchema,
)
from services.auth_service import (
    AuthenticationConfigurationError,
    InactiveUserError,
    InvalidAccessTokenError,
    InvalidCredentialsError,
    get_current_user,
    login,
)

router = APIRouter()
logger = logging.getLogger(__name__)
bearer_scheme = HTTPBearer(auto_error=False)


@router.post(
    "/login",
    response_model=LoginResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Incorrect email or password"
        },
        status.HTTP_403_FORBIDDEN: {"description": "User account is inactive"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Authentication configuration error"
        },
    },
)
def login_endpoint(
    login_data: LoginRequestSchema,
    db: Session = Depends(get_db),
):
    try:
        return login(login_data, db)
    except InvalidCredentialsError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        ) from error
    except InactiveUserError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        ) from error
    except AuthenticationConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication service is not configured correctly",
        ) from error
    except Exception as error:
        logger.error(
            "Unexpected authentication error (%s)",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to authenticate",
        ) from error


@router.get(
    "/me",
    response_model=CurrentUserResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing or invalid bearer token"
        },
        status.HTTP_403_FORBIDDEN: {"description": "User account is inactive"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Authentication configuration error"
        },
    },
)
def read_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return get_current_user(credentials.credentials, db)
    except InvalidAccessTokenError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except InactiveUserError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        ) from error
    except AuthenticationConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication service is not configured correctly",
        ) from error
    except Exception as error:
        logger.error(
            "Unexpected current-user authentication error (%s)",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to authenticate",
        ) from error
