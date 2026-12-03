from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.branch import Branch
from models.user import User
from schemas.user_schema import UserCreateSchema, UserUpdateSchema

password_hasher = PasswordHasher()


class DuplicateUserEmailError(Exception):
    pass


class UserBranchNotFoundError(Exception):
    pass


class UserNotFoundError(Exception):
    pass


class IncorrectCurrentPasswordError(Exception):
    pass


class SamePasswordError(Exception):
    pass


def create_user(data: UserCreateSchema, db: Session) -> User:
    if data.branch_id is not None:
        branch = db.query(Branch).filter(
            Branch.branch_id == data.branch_id
        ).first()
        if branch is None:
            raise UserBranchNotFoundError

    existing_user = db.query(User).filter(
        func.lower(User.email) == data.email
    ).first()
    if existing_user is not None:
        raise DuplicateUserEmailError

    new_user = User(
        full_name=data.full_name,
        email=data.email,
        password_hash=password_hasher.hash(data.password),
        role=data.role,
        is_active=True,
        branch_id=data.branch_id,
    )

    try:
        db.add(new_user)
        db.flush()
        db.refresh(new_user)
        db.commit()
    except IntegrityError as error:
        db.rollback()

        existing_user = db.query(User).filter(
            func.lower(User.email) == data.email
        ).first()
        if existing_user is not None:
            raise DuplicateUserEmailError from error

        if data.branch_id is not None:
            branch = db.query(Branch).filter(
                Branch.branch_id == data.branch_id
            ).first()
            if branch is None:
                raise UserBranchNotFoundError from error

        raise
    except Exception:
        db.rollback()
        raise

    return new_user


def update_user(
    user_id: int,
    data: UserUpdateSchema,
    db: Session,
) -> User:
    user = db.query(User).filter(User.user_id == user_id).first()
    if user is None:
        raise UserNotFoundError

    if data.branch_id is not None:
        branch = db.query(Branch).filter(
            Branch.branch_id == data.branch_id
        ).first()
        if branch is None:
            raise UserBranchNotFoundError

    duplicate_user = db.query(User).filter(
        func.lower(User.email) == data.email,
        User.user_id != user_id,
    ).first()
    if duplicate_user is not None:
        raise DuplicateUserEmailError

    try:
        user.full_name = data.full_name
        user.email = data.email
        user.role = data.role
        user.branch_id = data.branch_id
        user.is_active = data.is_active
        db.flush()
        db.refresh(user)
        db.commit()
    except IntegrityError as error:
        db.rollback()

        duplicate_user = db.query(User).filter(
            func.lower(User.email) == data.email,
            User.user_id != user_id,
        ).first()
        if duplicate_user is not None:
            raise DuplicateUserEmailError from error

        if data.branch_id is not None:
            branch = db.query(Branch).filter(
                Branch.branch_id == data.branch_id
            ).first()
            if branch is None:
                raise UserBranchNotFoundError from error

        raise
    except Exception:
        db.rollback()
        raise

    return user


def get_user_by_id(user_id: int, db: Session, current_user: User) -> User:
    query = db.query(User).filter(User.user_id == user_id)
    if current_user.role == "MANAGER":
        if current_user.branch_id is None:
            raise UserNotFoundError
        query = query.filter(User.branch_id == current_user.branch_id)

    user = query.first()
    if user is None:
        raise UserNotFoundError
    return user


def deactivate_user(user_id: int, db: Session) -> None:
    user = db.query(User).filter(User.user_id == user_id).first()
    if user is None:
        raise UserNotFoundError

    if not user.is_active:
        return

    try:
        user.is_active = False
        db.commit()
    except Exception:
        db.rollback()
        raise


def change_user_password(
    user_id: int,
    current_password: str,
    new_password: str,
    db: Session,
) -> None:
    user = db.query(User).filter(User.user_id == user_id).first()
    if user is None:
        raise UserNotFoundError

    try:
        password_hasher.verify(user.password_hash, current_password)
    except VerifyMismatchError as error:
        raise IncorrectCurrentPasswordError from error

    if current_password == new_password:
        raise SamePasswordError

    try:
        user.password_hash = password_hasher.hash(new_password)
        db.commit()
    except Exception:
        db.rollback()
        raise


def get_all_users(
    db: Session,
    current_user: User,
    role: str | None = None,
    is_active: bool | None = None,
    branch_id: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[User]:
    query = db.query(User)

    if current_user.role == "MANAGER":
        if current_user.branch_id is None:
            return []
        query = query.filter(User.branch_id == current_user.branch_id)

    if role is not None:
        query = query.filter(User.role == role)
    if is_active is not None:
        query = query.filter(User.is_active == is_active)
    if branch_id is not None:
        query = query.filter(User.branch_id == branch_id)

    return (
        query.order_by(User.user_id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
