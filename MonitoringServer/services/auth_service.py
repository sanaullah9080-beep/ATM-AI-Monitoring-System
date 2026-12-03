from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os

import jwt
from argon2.exceptions import VerifyMismatchError
from jwt.exceptions import PyJWTError
from sqlalchemy import func
from sqlalchemy.orm import Session

from models.user import User
from schemas.auth_schema import LoginRequestSchema, LoginResponseSchema
from services.user_service import password_hasher


class AuthenticationConfigurationError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


class InactiveUserError(Exception):
    pass


class InvalidAccessTokenError(Exception):
    pass


@dataclass(frozen=True)
class JWTSettings:
    secret_key: str
    algorithm: str
    expires_in_minutes: int


_MINIMUM_SECRET_LENGTH = {
    "HS256": 32,
    "HS384": 48,
    "HS512": 64,
}


def get_jwt_settings() -> JWTSettings:
    secret_key = os.getenv("JWT_SECRET_KEY")
    algorithm = os.getenv("JWT_ALGORITHM")
    expires_in_value = os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES")

    if not secret_key or not algorithm or not expires_in_value:
        raise AuthenticationConfigurationError

    algorithm = algorithm.strip().upper()
    minimum_secret_length = _MINIMUM_SECRET_LENGTH.get(algorithm)
    if minimum_secret_length is None:
        raise AuthenticationConfigurationError
    if len(secret_key.encode("utf-8")) < minimum_secret_length:
        raise AuthenticationConfigurationError

    try:
        expires_in_minutes = int(expires_in_value)
    except ValueError as error:
        raise AuthenticationConfigurationError from error
    if expires_in_minutes <= 0:
        raise AuthenticationConfigurationError

    return JWTSettings(
        secret_key=secret_key,
        algorithm=algorithm,
        expires_in_minutes=expires_in_minutes,
    )


def login(data: LoginRequestSchema, db: Session) -> LoginResponseSchema:
    settings = get_jwt_settings()
    user = db.query(User).filter(
        func.lower(User.email) == data.email
    ).first()
    if user is None:
        raise InvalidCredentialsError

    try:
        password_hasher.verify(user.password_hash, data.password)
    except VerifyMismatchError as error:
        raise InvalidCredentialsError from error

    if not user.is_active:
        raise InactiveUserError

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.expires_in_minutes)
    access_token = jwt.encode(
        {
            "sub": str(user.user_id),
            "exp": expires_at,
        },
        settings.secret_key,
        algorithm=settings.algorithm,
    )
    return LoginResponseSchema(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.expires_in_minutes * 60,
    )


def get_current_user(
    access_token: str,
    db: Session,
) -> User:
    settings = get_jwt_settings()
    try:
        claims = jwt.decode(
            access_token,
            settings.secret_key,
            algorithms=[settings.algorithm],
            options={"require": ["exp", "sub"]},
        )
    except PyJWTError as error:
        raise InvalidAccessTokenError from error

    subject = claims.get("sub")
    if (
        not isinstance(subject, str)
        or not subject.isascii()
        or not subject.isdecimal()
    ):
        raise InvalidAccessTokenError

    user_id = int(subject)
    if user_id <= 0:
        raise InvalidAccessTokenError

    user = db.query(User).filter(User.user_id == user_id).first()
    if user is None:
        raise InvalidAccessTokenError
    if not user.is_active:
        raise InactiveUserError

    return user
