from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.component import Component
from schemas.component_schema import ComponentCreateSchema


class DuplicateComponentNameError(Exception):
    pass


def create_component(data: ComponentCreateSchema, db: Session) -> Component:
    existing_component = db.query(Component).filter(
        Component.component_name == data.component_name
    ).first()
    if existing_component is not None:
        raise DuplicateComponentNameError

    component = Component(component_name=data.component_name)
    try:
        db.add(component)
        db.flush()
        db.refresh(component)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        existing_component = db.query(Component).filter(
            Component.component_name == data.component_name
        ).first()
        if existing_component is not None:
            raise DuplicateComponentNameError from error
        raise
    except Exception:
        db.rollback()
        raise

    return component


def get_all_components(db: Session) -> list[Component]:
    return db.query(Component).order_by(Component.component_id.asc()).all()


def get_component_by_id(component_id: int, db: Session) -> Component | None:
    return db.query(Component).filter(
        Component.component_id == component_id
    ).first()
