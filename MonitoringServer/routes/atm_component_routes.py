import logging

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from database import get_db
from schemas.atm_component_schema import (
    ATMComponentAssignmentSchema,
    ATMComponentsResponseSchema,
)
from schemas.component_status_schema import (
    ComponentStatusBatchSchema,
    ComponentStatusHistoryItemSchema,
    ComponentStatusUpdateResponseSchema,
)
from services.atm_component_service import (
    ATMNotFoundError,
    ComponentNotAssignedError,
    InvalidComponentIDsError,
    get_atm_components,
    get_component_status_history,
    report_component_statuses,
    replace_atm_components,
    StatusPersistenceConflictError,
)

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/{atm_id}/component-status",
    response_model=ComponentStatusUpdateResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "ATM or component not found"
        },
        status.HTTP_409_CONFLICT: {
            "description": "Component status persistence conflict"
        },
        422: {
            "description": "Invalid status batch or component is not assigned"
        },
    },
)
def post_component_statuses(
    status_data: ComponentStatusBatchSchema,
    atm_id: int = Path(gt=0),
    db: Session = Depends(get_db),
):
    try:
        return report_component_statuses(atm_id, status_data, db)
    except ATMNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ATM not found",
        ) from error
    except InvalidComponentIDsError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error
    except ComponentNotAssignedError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error
    except StatusPersistenceConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unable to persist component status batch",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error processing component status batch")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process component statuses",
        ) from error


@router.get(
    "/{atm_id}/component-status",
    response_model=ATMComponentsResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "ATM not found"},
    },
)
def read_component_statuses(
    atm_id: int = Path(gt=0),
    db: Session = Depends(get_db),
):
    try:
        return get_atm_components(atm_id, db)
    except ATMNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ATM not found",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error retrieving component statuses")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve component statuses",
        ) from error


@router.get(
    "/{atm_id}/component-status/history",
    response_model=list[ComponentStatusHistoryItemSchema],
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "ATM not found"},
    },
)
def read_component_status_history(
    atm_id: int = Path(gt=0),
    component_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        return get_component_status_history(
            atm_id,
            db,
            component_id=component_id,
            limit=limit,
            offset=offset,
        )
    except ATMNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ATM not found",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error retrieving component status history")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve component status history",
        ) from error


@router.get(
    "/{atm_id}/components",
    response_model=ATMComponentsResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "ATM not found"},
    },
)
def read_atm_components(
    atm_id: int = Path(gt=0),
    db: Session = Depends(get_db),
):
    try:
        return get_atm_components(atm_id, db)
    except ATMNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ATM not found",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error retrieving ATM components")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve ATM components",
        ) from error


@router.put(
    "/{atm_id}/components",
    response_model=ATMComponentsResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "ATM not found"},
        422: {
            "description": "One or more component IDs do not exist"
        },
    },
)
def replace_atm_components_endpoint(
    component_data: ATMComponentAssignmentSchema,
    atm_id: int = Path(gt=0),
    db: Session = Depends(get_db),
):
    try:
        return replace_atm_components(atm_id, component_data, db)
    except ATMNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ATM not found",
        ) from error
    except InvalidComponentIDsError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error
    except Exception as error:
        logger.exception("Unexpected error replacing ATM components")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to replace ATM components",
        ) from error
