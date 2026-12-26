# /home/nitesane98/Documents/Sistadim-ERP/api/routes/nlu_hybrid.py
"""NLU hybrid endpoint — canonical route (prefix ``/nlu``).

[FIX P0-5] Pipeline singleton sekarang dibangun di luar lock (double-
    checked locking yang lebih longgar) agar request pertama tidak
    memblokir request lain selama import Claude + Redis handshake.
    Konstruksi dijalankan sekali; lock hanya melindungi assignment.
"""
from __future__ import annotations

import hmac
import logging
import threading
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.ai.nlu import NLUPipeline
from src.config.settings import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/nlu", tags=["NLU"])

_pipeline: NLUPipeline | None = None
_pipeline_lock = threading.Lock()
_pipeline_building = threading.Event()


def _get_pipeline() -> NLUPipeline:
    """[FIX P0-5] Double-checked locking dengan konstruksi di luar lock.

    Alur:
      1. Fast path: pipeline sudah ada → return langsung.
      2. Pemanggil pertama: bangun pipeline TANPA memegang lock.
      3. Pemanggil lain: tunggu event selesai, lalu return.
    """
    global _pipeline
    if _pipeline is not None:
        return _pipeline

    with _pipeline_lock:
        if _pipeline is not None:
            return _pipeline
        if not _pipeline_building.is_set():
            _pipeline_building.set()
            build_here = True
        else:
            build_here = False

    if build_here:
        try:
            pipeline = NLUPipeline()
        finally:
            _pipeline_building.clear()
        with _pipeline_lock:
            _pipeline = pipeline
        return pipeline

    # Pemanggil lain menunggu pipeline dibangun.
    _pipeline_building.wait(timeout=30.0)
    if _pipeline is None:
        # Fallback: bangun sendiri jika timeout.
        with _pipeline_lock:
            if _pipeline is None:
                _pipeline = NLUPipeline()
    return _pipeline


class NLUHybridRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=4000)
    context: dict[str, Any] | None = None
    request_id: str | None = Field(default=None, max_length=160)


def _require_service_secret(
    x_service_secret: str | None,
    x_openclaw_secret: str | None,
) -> None:
    configured = settings.openclaw_shared_secret
    if not configured:
        raise HTTPException(
            status_code=503,
            detail="SERVICE_SHARED_SECRET belum dikonfigurasi.",
        )
    supplied = (x_service_secret or x_openclaw_secret or "").strip()
    if not supplied or not hmac.compare_digest(supplied, configured):
        raise HTTPException(status_code=401, detail="Service credential tidak valid.")


def _user_id(request: Request) -> str:
    user_id = str(getattr(request.state, "user_id", "") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=401, detail="Identitas user FastAPI tidak tersedia."
        )
    return user_id


@router.post("/hybrid")
async def nlu_hybrid(
    request: Request,
    x_service_secret: str | None = Header(default=None, alias="X-Service-Secret"),
    x_openclaw_secret: str | None = Header(default=None, alias="X-OpenClaw-Secret"),
):
    _require_service_secret(x_service_secret, x_openclaw_secret)
    user_id = _user_id(request)

    try:
        body = await request.json()
        payload = NLUHybridRequest.model_validate(body)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=400, detail="Payload NLU tidak valid.") from exc

    try:
        result = await _get_pipeline().resolve_async(
            payload.text, context=payload.context or {}
        )
    except Exception as exc:
        logger.exception(
            "NLU pipeline gagal request_id=%s user_id=%s",
            payload.request_id, user_id,
        )
        raise HTTPException(status_code=500, detail=f"NLU pipeline gagal: {exc}") from exc

    return {
        "ok": True,
        "message": "NLU hybrid selesai.",
        "data": {
            "request_id": payload.request_id,
            "user_id": user_id,
            "result": result.to_dict(),
        },
    }


@router.get("/hybrid/health")
async def nlu_hybrid_health(
    request: Request,
    x_service_secret: str | None = Header(default=None, alias="X-Service-Secret"),
    x_openclaw_secret: str | None = Header(default=None, alias="X-OpenClaw-Secret"),
):
    _require_service_secret(x_service_secret, x_openclaw_secret)
    user_id = _user_id(request)

    claude_configured = bool(
        str(getattr(settings, "claude_api_key", "") or "").strip()
    )
    return {
        "ok": True,
        "message": "NLU hybrid aktif.",
        "data": {
            "user_id": user_id,
            "pipeline": "L1-L4",
            "l4_provider": "claude",
            "claude_configured": claude_configured,
        },
    }


__all__ = ["router"]