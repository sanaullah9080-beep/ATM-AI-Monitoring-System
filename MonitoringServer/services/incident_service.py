from sqlalchemy import false
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.atm import ATM
from models.branch import Branch
from models.incident import Incident
from models.incident_action import IncidentAction
from models.user import User
from schemas.incident_schema import (
    IncidentActionCreateSchema,
    IncidentActionResponseSchema,
    IncidentBranchInfoSchema,
    IncidentDetailSchema,
    IncidentListItemSchema,
)


class IncidentNotFoundError(Exception):
    pass


def _visible_incident_query(db: Session, user: User):
    query = (
        db.query(Incident, ATM, Branch)
        .join(ATM, Incident.atm_id == ATM.atm_id)
        .outerjoin(Branch, ATM.branch_id == Branch.branch_id)
    )

    if user.role == "MANAGER":
        if user.branch_id is None:
            return query.filter(false())
        query = query.filter(ATM.branch_id == user.branch_id)
    elif user.role != "CEO":
        return query.filter(false())

    return query


def _incident_response_fields(
    incident: Incident,
    atm: ATM,
    branch: Branch | None,
) -> dict[str, object]:
    return {
        "incident_id": incident.incident_id,
        "atm_id": incident.atm_id,
        "component_id": incident.component_id,
        "incident_type": incident.incident_type,
        "severity": incident.severity,
        "status": incident.status,
        "detected_at": incident.detected_at,
        "resolved_at": incident.resolved_at,
        "atm": {
            "atm_id": atm.atm_id,
            "atm_code": atm.atm_code,
            "branch_id": atm.branch_id,
            "operational_status": atm.operational_status,
            "last_seen_at": atm.last_seen_at,
        },
        "branch": (
            IncidentBranchInfoSchema.model_validate(branch)
            if branch is not None
            else None
        ),
    }


def get_incidents(
    db: Session,
    user: User,
    *,
    limit: int,
    offset: int,
    atm_id: int | None = None,
    component_id: int | None = None,
    branch_id: int | None = None,
    incident_type: str | None = None,
    severity: str | None = None,
    status_filter: str | None = None,
) -> list[IncidentListItemSchema]:
    query = _visible_incident_query(db, user)

    if atm_id is not None:
        query = query.filter(Incident.atm_id == atm_id)
    if component_id is not None:
        query = query.filter(Incident.component_id == component_id)
    if branch_id is not None:
        query = query.filter(ATM.branch_id == branch_id)
    if incident_type is not None:
        query = query.filter(Incident.incident_type == incident_type)
    if severity is not None:
        query = query.filter(Incident.severity == severity)
    if status_filter is not None:
        query = query.filter(Incident.status == status_filter)

    rows = (
        query.order_by(
            Incident.detected_at.desc(),
            Incident.incident_id.desc(),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )

    return [
        IncidentListItemSchema(
            **_incident_response_fields(incident, atm, branch),
        )
        for incident, atm, branch in rows
    ]


def get_incident_by_id(
    incident_id: int,
    db: Session,
    user: User,
) -> IncidentDetailSchema:
    row = _visible_incident_query(db, user).filter(
        Incident.incident_id == incident_id,
    ).first()
    if row is None:
        raise IncidentNotFoundError

    incident, atm, branch = row
    actions = (
        db.query(IncidentAction)
        .filter(IncidentAction.incident_id == incident_id)
        .order_by(
            IncidentAction.action_time.asc(),
            IncidentAction.action_id.asc(),
        )
        .all()
    )

    return IncidentDetailSchema(
        **_incident_response_fields(incident, atm, branch),
        actions=[
            IncidentActionResponseSchema.model_validate(action)
            for action in actions
        ],
    )


def create_incident_action(
    incident_id: int,
    data: IncidentActionCreateSchema,
    db: Session,
    user: User,
) -> IncidentActionResponseSchema:
    row = _visible_incident_query(db, user).filter(
        Incident.incident_id == incident_id,
    ).first()
    if row is None:
        raise IncidentNotFoundError

    action = IncidentAction(
        incident_id=incident_id,
        action_description=data.action_description,
        action_taken_by=user.full_name,
    )

    try:
        db.add(action)
        db.flush()
        db.refresh(action)
        response = IncidentActionResponseSchema.model_validate(action)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        visible_incident = _visible_incident_query(db, user).filter(
            Incident.incident_id == incident_id,
        ).first()
        if visible_incident is None:
            raise IncidentNotFoundError from error
        raise
    except Exception:
        db.rollback()
        raise

    return response
