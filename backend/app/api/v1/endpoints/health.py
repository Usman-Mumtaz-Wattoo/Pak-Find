import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health", summary="Liveness Check")
async def health_check():
    """Process is up. Does not touch the database."""
    return {
        "status": "healthy",
        "project": settings.PROJECT_NAME,
        "version": settings.VERSION,
    }


@router.get("/health/ready", summary="Readiness Check")
async def readiness_check(db: AsyncSession = Depends(get_db)):
    """Ready to serve traffic: the database answers."""
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Readiness check failed: database unavailable")
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "down"})

    # Public and unauthenticated: report only what a load balancer needs. Which gateways, AI or
    # messaging providers are configured is deployment detail and is not disclosed here.
    return {"status": "ready", "database": "up"}
