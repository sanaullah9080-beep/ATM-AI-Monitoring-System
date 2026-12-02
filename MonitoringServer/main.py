
from fastapi import FastAPI

from functions import calculater
from routes.atm_routes import router as atm_router
from routes.branch_routes import router as branch_router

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
