import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from auth_dependencies import get_authenticated_user
from database import get_db
from models.user import User
from schemas.incident_schema import (
    IncidentActionCreateSchema,
    IncidentActionResponseSchema,
    IncidentDetailSchema,
    IncidentListItemSchema,
)
from services.incident_service import (
    IncidentNotFoundError,
    create_incident_action,
    get_incident_by_id,
    get_incidents,
)

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get(
    "/",
    response_model=list[IncidentListItemSchema],
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or invalid token"},
        status.HTTP_403_FORBIDDEN: {"description": "Insufficient access"},
    },
)
def read_incidents(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    atm_id: int | None = Query(default=None, gt=0),
    component_id: int | None = Query(default=None, gt=0),
    branch_id: int | None = Query(default=None, gt=0),
    incident_type: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    severity: Annotated[str | None, Query(min_length=1, max_length=20)] = None,
    status_filter: Annotated[
        str | None,
        Query(alias="status", min_length=1, max_length=20),
    ] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> list[IncidentListItemSchema]:
    text_filters = {
        "incident_type": incident_type,
        "severity": severity,
        "status": status_filter,
    }
    if any(value is not None and not value.strip() for value in text_filters.values()):
        raise HTTPException(
            status_code=422,
            detail="Text filters must not be blank",
        )

    try:
        return get_incidents(
            db,
            user,
            limit=limit,
            offset=offset,
            atm_id=atm_id,
            component_id=component_id,
            branch_id=branch_id,
            incident_type=incident_type.strip() if incident_type else None,
            severity=severity.strip() if severity else None,
            status_filter=status_filter.strip() if status_filter else None,
        )
    except Exception as error:
        logger.exception("Unexpected error retrieving incidents")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve incidents",
        ) from error


@router.get(
    "/{incident_id}",
    response_model=IncidentDetailSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or invalid token"},
        status.HTTP_403_FORBIDDEN: {"description": "Insufficient access"},
        status.HTTP_404_NOT_FOUND: {"description": "Incident not found"},
    },
)
def read_incident(
    incident_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> IncidentDetailSchema:
    try:
        return get_incident_by_id(incident_id, db, user)
    except IncidentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error retrieving incident")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve incident",
        ) from error


@router.post(
    "/{incident_id}/actions",
    response_model=IncidentActionResponseSchema,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or invalid token"},
        status.HTTP_403_FORBIDDEN: {"description": "Insufficient access"},
        status.HTTP_404_NOT_FOUND: {"description": "Incident not found"},
    },
)
def create_incident_action_endpoint(
    action_data: IncidentActionCreateSchema,
    incident_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> IncidentActionResponseSchema:
    try:
        return create_incident_action(incident_id, action_data, db, user)
    except IncidentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error creating incident action")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create incident action",
        ) from error
