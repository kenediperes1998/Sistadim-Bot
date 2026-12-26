# /home/nitesane98/Documents/Sistadim-ERP/api/routes/actions_gateway.py
"""Deterministic Action Gateway — canonical route.

Sebelumnya berada di bawah prefix `/openclaw`. Namespace `/openclaw`
dihapus karena OpenClaw adalah klien eksternal, bukan layer backend.
Endpoint ini adalah muka publik dari ``src.actions.ActionExecutor`` dan
boleh dipanggil oleh klien mana pun (WhatsApp, Dashboard, OpenClaw,
service internal) selama lolos middleware session/JWT + service secret.

Kontrak:
    POST /actions/invoke   → usulkan action (bisa berhenti di confirmation)
    POST /actions/confirm  → konfirmasi action mutasi yang tertunda
    GET  /actions/catalog  → daftar action yang tersedia untuk user

Autentikasi:
    - Header `X-Service-Secret` wajib (fallback `X-OpenClaw-Secret`
      dipertahankan agar klien lama tidak putus).
    - Middleware global tetap memvalidasi session/JWT.
    - Identitas aktor (user_id) selalu dari session server,
      BUKAN dari header X-User-ID.
"""
from __future__ import annotations

import hmac
import logging
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import ValidationError

from src.actions.executor import ActionExecutor
from src.actions.registry_setup import registry
from src.actions.schemas import (
    ActionConfirmationRequest,
    OpenClawActionRequest,
)
from src.auth.runtime import access_manager
from src.config.settings import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/actions", tags=["Actions"])

_executor = ActionExecutor(
    registry=registry,
    access_manager=access_manager,
)


def _require_service_secret(
    x_service_secret: str | None,
    x_openclaw_secret: str | None,
) -> None:
    """Validasi service-to-service secret.

    Canonical header: ``X-Service-Secret``.
    Alias (backward-compat): ``X-OpenClaw-Secret``.
    """
    configured = settings.openclaw_shared_secret
    if not configured:
        raise HTTPException(
            status_code=503,
            detail="SERVICE_SHARED_SECRET belum dikonfigurasi.",
        )
    supplied = (x_service_secret or x_openclaw_secret or "").strip()
    if not supplied or not hmac.compare_digest(supplied, configured):
        raise HTTPException(status_code=401, detail="Service credential tidak valid.")


def _require_actions_enabled() -> None:
    if not settings.openclaw_structured_actions_enabled:
        raise HTTPException(
            status_code=503,
            detail="Structured actions nonaktif (OPENCLAW_STRUCTURED_ACTIONS_ENABLED=false).",
        )


def _user_id(request: Request) -> str:
    user_id = str(getattr(request.state, "user_id", "") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=401, detail="Identitas user FastAPI tidak tersedia."
        )
    return user_id


@router.post("/invoke")
async def actions_invoke(
    request: Request,
    x_service_secret: str | None = Header(default=None, alias="X-Service-Secret"),
    x_openclaw_secret: str | None = Header(default=None, alias="X-OpenClaw-Secret"),
):
    """Deterministic Action Gateway: klien proposes, FastAPI executes."""
    _require_service_secret(x_service_secret, x_openclaw_secret)
    _require_actions_enabled()

    try:
        body = await request.json()
        payload = OpenClawActionRequest.model_validate(body)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(
            status_code=400,
            detail="Payload action tidak valid.",
        ) from exc

    user_id = _user_id(request)
    response = await _executor.execute(payload, user_id)
    return response.model_dump()


@router.post("/confirm")
async def actions_confirm(
    request: Request,
    x_service_secret: str | None = Header(default=None, alias="X-Service-Secret"),
    x_openclaw_secret: str | None = Header(default=None, alias="X-OpenClaw-Secret"),
):
    """Confirm a pending mutation action previously proposed via /actions/invoke."""
    _require_service_secret(x_service_secret, x_openclaw_secret)
    _require_actions_enabled()

    try:
        body = await request.json()
        payload = ActionConfirmationRequest.model_validate(body)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(
            status_code=400,
            detail="Payload confirmation tidak valid.",
        ) from exc

    user_id = _user_id(request)

    confirmation = _executor.confirmation_store.get(payload.confirmation_token)
    if confirmation is None:
        raise HTTPException(
            status_code=404,
            detail="Token konfirmasi tidak ditemukan atau kadaluarsa.",
        )

    action_request = OpenClawActionRequest(
        request_id=payload.request_id,
        conversation_id=confirmation.get("conversation_id", ""),
        channel="web",
        action=str(confirmation.get("action") or ""),
        parameters=confirmation.get("parameters", {}),
    )
    response = await _executor.confirm(
        token=payload.confirmation_token,
        request=action_request,
        user_id=user_id,
    )
    return response.model_dump()


@router.get("/catalog")
async def actions_catalog(
    request: Request,
    x_service_secret: str | None = Header(default=None, alias="X-Service-Secret"),
    x_openclaw_secret: str | None = Header(default=None, alias="X-OpenClaw-Secret"),
):
    """Tool catalog (schema + permission) untuk user, difilter oleh permission."""
    _require_service_secret(x_service_secret, x_openclaw_secret)
    _require_actions_enabled()

    user_id = _user_id(request)
    try:
        permission_codes = [
            str(code)
            for code in access_manager.authorization.permission_codes(user_id)
            if code
        ]
    except Exception as exc:
        logger.warning("permission_codes gagal user=%s: %s", user_id, exc)
        permission_codes = []
    tools = _executor.catalog(user_id, permission_codes)
    return {"tools": tools}


__all__ = ["router"]