from sqlalchemy.exc import IntegrityError
from sqlalchemy import false
from sqlalchemy.orm import Session

from models.atm import ATM
from models.branch import Branch
from models.component import ATMComponentStatus, Component
from models.user import User
from schemas.atm_schema import ATMCreateSchema, ATMUpdateSchema


class BranchNotFoundError(Exception):
    pass


class DuplicateATMCodeError(Exception):
    pass


class ATMNotFoundError(Exception):
    pass


class ATMDeletionConflictError(Exception):
    pass


class InvalidComponentIDsError(Exception):
    def __init__(self, component_ids: list[int]):
        self.component_ids = component_ids
        super().__init__(f"Unknown component IDs: {component_ids}")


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

    if data.component_ids:
        existing_component_ids = {
            component_id
            for (component_id,) in db.query(Component.component_id).filter(
                Component.component_id.in_(data.component_ids)
            ).all()
        }
        missing_component_ids = sorted(
            set(data.component_ids) - existing_component_ids
        )
        if missing_component_ids:
            raise InvalidComponentIDsError(missing_component_ids)

    new_atm = ATM(
        branch_id=data.branch_id,
        atm_code=data.atm_code,
    )

    try:
        db.add(new_atm)
        db.flush()
        for component_id in data.component_ids:
            db.add(
                ATMComponentStatus(
                    atm_id=new_atm.atm_id,
                    component_id=component_id,
                    status="UNKNOWN",
                )
            )
        db.refresh(new_atm)
        db.commit()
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
    except Exception:
        db.rollback()
        raise

    return new_atm


def get_all_atms(db: Session, user: User) -> list[ATM]:
    query = db.query(ATM)
    if user.role == "MANAGER":
        if user.branch_id is None:
            query = query.filter(false())
        else:
            query = query.filter(ATM.branch_id == user.branch_id)
    return query.order_by(ATM.atm_id.asc()).all()


def get_atm_by_id(atm_id: int, db: Session, user: User) -> ATM:
    query = db.query(ATM).filter(ATM.atm_id == atm_id)
    if user.role == "MANAGER":
        if user.branch_id is None:
            raise ATMNotFoundError
        query = query.filter(ATM.branch_id == user.branch_id)

    atm = query.first()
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
