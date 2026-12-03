
from fastapi import FastAPI

from functions import calculater
from routes.atm_routes import router as atm_router
from routes.atm_component_routes import router as atm_component_router
from routes.auth_routes import router as auth_router
from routes.branch_routes import router as branch_router
from routes.component_routes import router as component_router
from routes.incident_routes import router as incident_router
from routes.user_routes import router as user_router

app = FastAPI(
    title="ATM AI Monitoring System",
    description="Backend API for ATM monitoring and incident detection",
    version="1.0.0"
)

app.include_router(
    branch_router,
    prefix="/api/branches",
    tags=["Branch Management"]
)

app.include_router(
    atm_router,
    prefix="/api/atms",
    tags=["ATM Management"]
)

app.include_router(
    atm_component_router,
    prefix="/api/atms",
    tags=["ATM Component Management"]
)

app.include_router(
    component_router,
    prefix="/api/components",
    tags=["Component Management"]
)

app.include_router(
    user_router,
    prefix="/api/users",
    tags=["User Management"]
)

app.include_router(
    incident_router,
    prefix="/api/incidents",
    tags=["Incident Management"]
)

app.include_router(
    auth_router,
    prefix="/api/auth",
    tags=["Authentication"]
)


@app.get("/")
def home():
    return {
        "message": "ATM Monitoring Server is running"
    }




@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }
