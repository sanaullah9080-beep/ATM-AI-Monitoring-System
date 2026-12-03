import logging

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.orm import Session

from database import get_db
from schemas.component_schema import (
    ComponentCreateSchema,
    ComponentResponseSchema,
)
from services.component_service import (
    DuplicateComponentNameError,
    create_component,
    get_all_components,
    get_component_by_id,
)

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/",
    response_model=ComponentResponseSchema,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_409_CONFLICT: {
            "description": "Component name already exists"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "Unexpected server error"
        },
    },
)
def create_component_endpoint(
    component_data: ComponentCreateSchema,
    db: Session = Depends(get_db),
):
    try:
        return create_component(component_data, db)
    except DuplicateComponentNameError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Component name already exists",
        ) from error
    except Exception as error:
        logger.exception("Unexpected error registering component")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to register component",
        ) from error


@router.get(
    "/",
    response_model=list[ComponentResponseSchema],
    status_code=status.HTTP_200_OK,
)
def read_all_components(db: Session = Depends(get_db)):
    try:
        return get_all_components(db)
    except Exception as error:
        logger.exception("Unexpected error retrieving components")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve components",
        ) from error


@router.get(
    "/{component_id}",
    response_model=ComponentResponseSchema,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Component not found"},
    },
)
def read_component(
    component_id: int = Path(gt=0),
    db: Session = Depends(get_db),
):
    try:
        component = get_component_by_id(component_id, db)
    except Exception as error:
        logger.exception("Unexpected error retrieving component")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve component",
        ) from error

    if component is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Component not found",
        )
    return component
