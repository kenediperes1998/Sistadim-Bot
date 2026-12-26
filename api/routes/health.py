# /home/nitesane98/Documents/Sistadim-ERP/api/routes/health.py

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
import logging

from src.cache import get_cache_client

router = APIRouter()
logger = logging.getLogger(__name__)

@router.get("/")
async def health_check(request: Request):
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "SISTADIM ChatBot API",
        "version": "3.0.0"
    }

@router.get("/ping")
async def ping():
    """Ping endpoint."""
    return {"status": "pong"}

@router.get("/redis")
async def redis_health():
    """Redis cache health check.

    Masalah: P2-4 — status "disabled" (REDIS_ENABLED=false)
    sebelumnya mengembalikan HTTP 503 padahal itu konfigurasi sah.
    Perubahan: disabled → 200; healthy → 200; unhealthy → 503.
    """
    client = get_cache_client()
    health = await client.health()
    status = str(health.get("status") or "").lower()
    if status == "unhealthy":
        status_code = 503
    else:
        # healthy / disabled / initializing → 200
        status_code = 200
    return JSONResponse(content=health, status_code=status_code)