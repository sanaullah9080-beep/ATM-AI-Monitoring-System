from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.atm import ATM
from models.component import ATMComponentStatus, Component, StatusHistory
from schemas.atm_component_schema import (
    ATMComponentAssignmentSchema,
    ATMComponentsResponseSchema,
)
from schemas.component_status_schema import (
    ComponentStatusBatchSchema,
    ComponentStatusHistoryItemSchema,
    ComponentStatusUpdateResponseSchema,
)


class ATMNotFoundError(Exception):
    pass


class InvalidComponentIDsError(Exception):
    def __init__(self, component_ids: list[int]):
        self.component_ids = component_ids
        super().__init__(f"Unknown component IDs: {component_ids}")


class ComponentNotAssignedError(Exception):
    def __init__(self, component_ids: list[int]):
        self.component_ids = component_ids
        super().__init__(f"Components are not assigned to ATM: {component_ids}")


class StatusPersistenceConflictError(Exception):
    pass


def _validate_component_ids(component_ids: list[int], db: Session) -> None:
    if not component_ids:
        return

    existing_ids = {
        component_id
        for (component_id,) in db.query(Component.component_id).filter(
            Component.component_id.in_(component_ids)
        ).all()
    }
    missing_ids = sorted(set(component_ids) - existing_ids)
    if missing_ids:
        raise InvalidComponentIDsError(missing_ids)


def report_component_statuses(
    atm_id: int,
    data: ComponentStatusBatchSchema,
    db: Session,
) -> ComponentStatusUpdateResponseSchema:
    atm = db.query(ATM).filter(ATM.atm_id == atm_id).first()
    if atm is None:
        raise ATMNotFoundError

    component_ids = [item.component_id for item in data.statuses]
    _validate_component_ids(component_ids, db)

    assignments = db.query(ATMComponentStatus).filter(
        ATMComponentStatus.atm_id == atm_id,
        ATMComponentStatus.component_id.in_(component_ids),
    ).with_for_update().all()
    assignments_by_id = {
        assignment.component_id: assignment
        for assignment in assignments
    }
    unassigned_ids = sorted(set(component_ids) - set(assignments_by_id))
    if unassigned_ids:
        raise ComponentNotAssignedError(unassigned_ids)

    changed_count = 0
    try:
        for item in data.statuses:
            assignment = assignments_by_id[item.component_id]
            if assignment.status != item.status:
                db.add(
                    StatusHistory(
                        atm_id=atm_id,
                        component_id=item.component_id,
                        status=item.status,
                    )
                )
                assignment.status = item.status
                changed_count += 1

            assignment.last_updated = func.current_timestamp()

        db.flush()
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise StatusPersistenceConflictError from error
    except Exception:
        db.rollback()
        raise

    processed_count = len(data.statuses)
    return ComponentStatusUpdateResponseSchema(
        atm_id=atm_id,
        processed_count=processed_count,
        changed_count=changed_count,
        unchanged_count=processed_count - changed_count,
        message="Component statuses processed successfully",
    )


def get_atm_components(atm_id: int, db: Session) -> ATMComponentsResponseSchema:
    atm = db.query(ATM).filter(ATM.atm_id == atm_id).first()
    if atm is None:
        raise ATMNotFoundError

    rows = db.query(
        ATMComponentStatus.component_id,
        Component.component_name,
        ATMComponentStatus.status,
        ATMComponentStatus.last_updated,
    ).join(
        Component,
        Component.component_id == ATMComponentStatus.component_id,
    ).filter(
        ATMComponentStatus.atm_id == atm_id
    ).order_by(
        ATMComponentStatus.component_id.asc()
    ).all()

    return ATMComponentsResponseSchema(
        atm_id=atm_id,
        components=[
            {
                "component_id": component_id,
                "component_name": component_name,
                "status": status,
                "last_updated": last_updated,
            }
            for component_id, component_name, status, last_updated in rows
        ],
    )


def get_component_status_history(
    atm_id: int,
    db: Session,
    *,
    component_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[ComponentStatusHistoryItemSchema]:
    atm = db.query(ATM).filter(ATM.atm_id == atm_id).first()
    if atm is None:
        raise ATMNotFoundError

    query = db.query(
        StatusHistory.history_id,
        StatusHistory.atm_id,
        StatusHistory.component_id,
        Component.component_name,
        StatusHistory.status,
        StatusHistory.recorded_at,
    ).join(
        Component,
        Component.component_id == StatusHistory.component_id,
    ).filter(
        StatusHistory.atm_id == atm_id
    )
    if component_id is not None:
        query = query.filter(StatusHistory.component_id == component_id)

    rows = query.order_by(
        StatusHistory.recorded_at.desc(),
        StatusHistory.history_id.desc(),
    ).limit(limit).offset(offset).all()

    return [
        ComponentStatusHistoryItemSchema(
            history_id=history_id,
            atm_id=history_atm_id,
            component_id=history_component_id,
            component_name=component_name,
            status=status,
            recorded_at=recorded_at,
        )
        for (
            history_id,
            history_atm_id,
            history_component_id,
            component_name,
            status,
            recorded_at,
        ) in rows
    ]


def replace_atm_components(
    atm_id: int,
    data: ATMComponentAssignmentSchema,
    db: Session,
) -> ATMComponentsResponseSchema:
    atm = db.query(ATM).filter(ATM.atm_id == atm_id).first()
    if atm is None:
        raise ATMNotFoundError

    _validate_component_ids(data.component_ids, db)

    try:
        existing_assignments = db.query(ATMComponentStatus).filter(
            ATMComponentStatus.atm_id == atm_id
        ).all()
        existing_by_id = {
            assignment.component_id: assignment
            for assignment in existing_assignments
        }
        requested_ids = set(data.component_ids)

        for component_id, assignment in existing_by_id.items():
            if component_id not in requested_ids:
                db.delete(assignment)

        for component_id in data.component_ids:
            if component_id not in existing_by_id:
                db.add(
                    ATMComponentStatus(
                        atm_id=atm_id,
                        component_id=component_id,
                        status="UNKNOWN",
                    )
                )

        db.flush()
        rows = db.query(
            ATMComponentStatus.component_id,
            Component.component_name,
            ATMComponentStatus.status,
            ATMComponentStatus.last_updated,
        ).join(
            Component,
            Component.component_id == ATMComponentStatus.component_id,
        ).filter(
            ATMComponentStatus.atm_id == atm_id
        ).order_by(
            ATMComponentStatus.component_id.asc()
        ).all()

        result = ATMComponentsResponseSchema(
            atm_id=atm_id,
            components=[
                {
                    "component_id": component_id,
                    "component_name": component_name,
                    "status": status,
                    "last_updated": last_updated,
                }
                for component_id, component_name, status, last_updated in rows
            ],
        )
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
