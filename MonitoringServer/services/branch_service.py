
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from models.atm import ATM
from models.branch import Branch
from models.user import User
from schemas.branch_schema import BranchCreateSchema, BranchUpdateSchema


class BranchNotFoundError(Exception):
    pass


class DuplicateBranchCodeError(Exception):
    pass


class BranchDeletionConflictError(Exception):
    pass


def register_branch(
    data: BranchCreateSchema,
    db: Session
) -> Branch | None:

    # Check whether branch code already exists
    existing_branch = db.query(Branch).filter(
        Branch.branch_code == data.branch_code
    ).first()

    if existing_branch:
        return None

    # Create new branch
    new_branch = Branch(
        branch_code=data.branch_code,
        branch_name=data.branch_name,
        city=data.city,
        address=data.address
    )

    try:
        db.add(new_branch)
        db.commit()
        db.refresh(new_branch)

        return new_branch

    except IntegrityError:
        db.rollback()
        existing_branch = db.query(Branch).filter(
            Branch.branch_code == data.branch_code
        ).first()

        if existing_branch:
            return None

        raise


def get_all_branches(db: Session, user: User) -> list[Branch]:
    query = db.query(Branch)
    if user.role == "MANAGER":
        if user.branch_id is None:
            return []
        query = query.filter(Branch.branch_id == user.branch_id)
    return query.all()


def get_branch_by_id(
    branch_id: int,
    db: Session,
    user: User | None = None,
) -> Branch:
    query = db.query(Branch).filter(Branch.branch_id == branch_id)
    if user is not None and user.role == "MANAGER":
        if user.branch_id is None:
            raise BranchNotFoundError
        query = query.filter(Branch.branch_id == user.branch_id)

    branch = query.first()
    if branch is None:
        raise BranchNotFoundError
    return branch


def update_branch(
    branch_id: int,
    data: BranchUpdateSchema,
    db: Session,
) -> Branch:
    branch = get_branch_by_id(branch_id, db)
    duplicate_branch = db.query(Branch).filter(
        Branch.branch_code == data.branch_code,
        Branch.branch_id != branch_id,
    ).first()
    if duplicate_branch is not None:
        raise DuplicateBranchCodeError

    try:
        branch.branch_code = data.branch_code
        branch.branch_name = data.branch_name
        branch.city = data.city
        branch.address = data.address
        db.flush()
        db.commit()
        db.refresh(branch)
    except IntegrityError as error:
        db.rollback()
        duplicate_branch = db.query(Branch).filter(
            Branch.branch_code == data.branch_code,
            Branch.branch_id != branch_id,
        ).first()
        if duplicate_branch is not None:
            raise DuplicateBranchCodeError from error
        raise
    except Exception:
        db.rollback()
        raise

    return branch


def delete_branch(branch_id: int, db: Session) -> None:
    branch = get_branch_by_id(branch_id, db)
    atm_reference = db.query(ATM.atm_id).filter(
        ATM.branch_id == branch_id
    ).first()
    user_reference = db.query(User.user_id).filter(
        User.branch_id == branch_id
    ).first()
    if atm_reference is not None or user_reference is not None:
        raise BranchDeletionConflictError

    try:
        db.delete(branch)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise BranchDeletionConflictError from error
    except Exception:
        db.rollback()
        raise
