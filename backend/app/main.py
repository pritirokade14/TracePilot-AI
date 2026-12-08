from fastapi import FastAPI

from app.core.config import settings

from app.api.v1.projects import router as projects_router

from app.api.v1.auth import router as auth_router

from app.api.v1.logs import router as logs_router

from app.api.v1.incidents import router as incidents_router

app = FastAPI(
    title=settings.APP_NAME,
    description="AI-powered incident investigation and root cause analysis platform.",
    version="0.1.0",
)


app.include_router(
    auth_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    projects_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(logs_router, prefix=settings.API_V1_PREFIX)

app.include_router(
    incidents_router,
    prefix=settings.API_V1_PREFIX,
)

@app.get("/")
def root():
    return {
        "application": settings.APP_NAME,
        "message": "Welcome to TracePilot AI",
        "status": "running",
    }


@app.get("/api/v1/health")
def health_check():
    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }