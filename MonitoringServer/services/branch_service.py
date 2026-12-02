
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from models.branch import Branch
from schemas.branch_schema import BranchCreateSchema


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


def get_all_branches(db: Session):

    branches = db.query(Branch).all()

    return branches
