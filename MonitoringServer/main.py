
from fastapi import FastAPI

from functions import calculater

app = FastAPI(
    title="AI Monitoring System",
    description="API for ATM monitoring, status tracking, and incident management.",
    version="1.0.0"
)


@app.get("/")
def home():
    
    return {
        "message": "AI Monitoring System API is running",
        "status": "success"
    }

@app.get("/calculater")
def get_calculater():
    return calculater()

@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


from fastapi import FastAPI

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


@app.get("/")
def home():
    return {
        "message": "ATM Monitoring Server is running"
    }
    
    
