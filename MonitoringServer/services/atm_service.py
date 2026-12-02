from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.atm import ATM
from models.branch import Branch
from schemas.atm_schema import ATMCreateSchema, ATMUpdateSchema


class BranchNotFoundError(Exception):
    pass


class DuplicateATMCodeError(Exception):
    pass


class ATMNotFoundError(Exception):
    pass


class ATMDeletionConflictError(Exception):
    pass


def register_atm(data: ATMCreateSchema, db: Session) -> ATM:
    branch = db.query(Branch).filter(
        Branch.branch_id == data.branch_id
    ).first()
    if branch is None:
        raise BranchNotFoundError

    existing_atm = db.query(ATM).filter(
        ATM.atm_code == data.atm_code
    ).first()
    if existing_atm is not None:
        raise DuplicateATMCodeError

    new_atm = ATM(
        branch_id=data.branch_id,
        atm_code=data.atm_code,
    )

    try:
        db.add(new_atm)
        db.commit()
        db.refresh(new_atm)
    except IntegrityError as error:
        db.rollback()

        existing_atm = db.query(ATM).filter(
            ATM.atm_code == data.atm_code
        ).first()
        if existing_atm is not None:
            raise DuplicateATMCodeError from error

        branch = db.query(Branch).filter(
            Branch.branch_id == data.branch_id
        ).first()
        if branch is None:
            raise BranchNotFoundError from error

        raise

    return new_atm


def get_all_atms(db: Session) -> list[ATM]:
    return db.query(ATM).order_by(ATM.atm_id.asc()).all()


def get_atm_by_id(atm_id: int, db: Session) -> ATM:
    atm = db.query(ATM).filter(ATM.atm_id == atm_id).first()
    if atm is None:
        raise ATMNotFoundError
    return atm


def update_atm(atm_id: int, data: ATMUpdateSchema, db: Session) -> ATM:
    atm = db.query(ATM).filter(ATM.atm_id == atm_id).first()
    if atm is None:
        raise ATMNotFoundError

    if data.branch_id is not None:
        branch = db.query(Branch).filter(
            Branch.branch_id == data.branch_id
        ).first()
        if branch is None:
            raise BranchNotFoundError

    if data.atm_code != atm.atm_code:
        existing_atm = db.query(ATM).filter(
            ATM.atm_code == data.atm_code,
            ATM.atm_id != atm_id,
        ).first()
        if existing_atm is not None:
            raise DuplicateATMCodeError

    atm.branch_id = data.branch_id
    atm.atm_code = data.atm_code

    try:
        db.commit()
        db.refresh(atm)
    except IntegrityError as error:
        db.rollback()

        existing_atm = db.query(ATM).filter(
            ATM.atm_code == data.atm_code,
            ATM.atm_id != atm_id,
        ).first()
        if existing_atm is not None:
            raise DuplicateATMCodeError from error

        if data.branch_id is not None:
            branch = db.query(Branch).filter(
                Branch.branch_id == data.branch_id
            ).first()
            if branch is None:
                raise BranchNotFoundError from error

        raise

    return atm


def delete_atm(atm_id: int, db: Session) -> None:
    atm = db.query(ATM).filter(ATM.atm_id == atm_id).first()
    if atm is None:
        raise ATMNotFoundError

    try:
        db.delete(atm)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise ATMDeletionConflictError from error
