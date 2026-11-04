
from fastapi import FastAPI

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


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }
