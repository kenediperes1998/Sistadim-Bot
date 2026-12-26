"""Endpoint MCP HTTP — JSON-RPC 2.0 di `POST /mcp`.

Kontrak:
    POST /mcp  → JSON-RPC 2.0 single atau batch
    GET  /mcp  → metadata protocol (read-only, untuk discovery)

Auth:
    X-Service-Secret (wajib) — service-to-service
    Authorization: Bearer <JWT>  ATAU  X-Session-ID — via middleware

Endpoint ini tidak menyentuh PostgreSQL/Sheets secara langsung.
Eksekusi didelegasikan ke `ActionExecutor` yang sudah ada.
"""
from __future__ import annotations

import hmac
import logging
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from src.config.settings import settings
from src.mcp.server import (
    _PROTOCOL_VERSION,
    _SERVER_NAME,
    _SERVER_VERSION,
    get_mcp_handler,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["MCP"])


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
        raise HTTPException(
            status_code=401, detail="Service credential tidak valid.",
        )


def _user_id(request: Request) -> str:
    user_id = str(getattr(request.state, "user_id", "") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Identitas user tidak tersedia pada session.",
        )
    return user_id


@router.post("/mcp")
async def mcp_endpoint(
    request: Request,
    x_service_secret: str | None = Header(default=None, alias="X-Service-Secret"),
    x_openclaw_secret: str | None = Header(default=None, alias="X-OpenClaw-Secret"),
):
    _require_service_secret(x_service_secret, x_openclaw_secret)
    user_id = _user_id(request)

    try:
        body: Any = await request.json()
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail="Body JSON tidak valid.",
        ) from exc

    handler = get_mcp_handler()

    if isinstance(body, list):
        results: list[dict[str, Any]] = []
        for item in body:
            try:
                result = await handler.handle(item, user_id=user_id)
            except Exception as exc:
                logger.exception("MCP batch item gagal")
                results.append({
                    "jsonrpc": "2.0",
                    "id": item.get("id") if isinstance(item, dict) else None,
                    "error": {"code": -32603, "message": str(exc)},
                })
                continue
            if result is not None:
                results.append(result)
        return JSONResponse(content=results)

    if not isinstance(body, dict):
        raise HTTPException(
            status_code=400,
            detail="Body harus JSON object/array.",
        )

    result = await handler.handle(body, user_id=user_id)
    if result is None:
        # Notification: 204 No Content.
        return Response(status_code=204)
    return JSONResponse(content=result)


@router.get("/mcp")
async def mcp_info() -> dict[str, Any]:
    """Metadata protocol (read-only, public)."""
    return {
        "protocol": "mcp",
        "protocolVersion": _PROTOCOL_VERSION,
        "serverInfo": {"name": _SERVER_NAME, "version": _SERVER_VERSION},
        "transport": "http-jsonrpc",
        "endpoint": "/mcp",
        "auth": {
            "service_secret_header": "X-Service-Secret",
            "user_session": "Authorization: Bearer <JWT> atau X-Session-ID",
        },
    }


__all__ = ["router"]