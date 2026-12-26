# /home/nitesane98/Documents/Sistadim-ERP/src/security/middleware.py
from __future__ import annotations

from typing import Callable

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from src.auth.runtime import auth_service, authorization


_PUBLIC_EXACT = {"/", "/health", "/openapi.json", "/docs", "/redoc"}
_PUBLIC_EXACT.update({
    "/dashboard", "/dashboard/", "/dashboard/index.html",
    "/dashboard/styles.css", "/dashboard/tailwind.css", "/dashboard/data.js", "/dashboard/app.js",
})
_PUBLIC_PREFIXES = (
    "/docs/", "/redoc/", "/invoice/csv/", "/invoice/xlsx/",
    "/invoice/xlsx-range/",
)
_PUBLIC_AUTH = ("/auth/login", "/auth/signup", "/auth/registration-options")
_PUBLIC_WEBHOOKS = ("/whatsapp/webhook",)


def _permission_for(path: str, method: str) -> str | None:
    """Map endpoint ke permission yang memang didefinisikan Spreadsheet A."""
    clean = path.strip("/").split("/")
    if not clean:
        return None
    module = clean[0].lower()
    method = method.upper()

    if module == "users":
        if method == "POST" and path.strip("/").rstrip("/").endswith("/approve"):
            return "users.update"
        return {"GET": "users.read", "POST": "users.create", "PUT": "users.update", "DELETE": "users.disable"}.get(method)
    if module == "categories" or module == "units":
        return {"GET": f"{module}.read", "POST": f"{module}.create", "PUT": f"{module}.update", "DELETE": f"{module}.delete"}.get(method)
    if module == "penjualan":
        return {"GET": "penjualan.read", "POST": "penjualan.create", "PUT": "penjualan.update", "DELETE": "penjualan.update"}.get(method)
    if module == "invoice":
        return {"GET": "invoice.read", "POST": "invoice.approve", "PUT": "invoice.update", "DELETE": "invoice.void"}.get(method)
    if module == "payment":
        return {"GET": "pembayaran.read", "POST": "pembayaran.create", "PUT": "pembayaran.update", "DELETE": "pembayaran.cancel"}.get(method)
    if module == "commission":
        return {"GET": "komisi.read", "POST": "komisi.create", "PUT": "komisi.update", "DELETE": "komisi.cancel"}.get(method)
    if module == "delivery":
        if len(clean) >= 2 and clean[1].lower() == "cctv-verification" and method == "POST":
            return "pengiriman.verify"
        if len(clean) >= 3 and clean[-1].lower() == "cctv-verification" and method == "POST":
            return "pengiriman.verify"
        return {"GET": "pengiriman.read", "POST": "pengiriman.create", "PUT": "pengiriman.update", "DELETE": "pengiriman.cancel"}.get(method)
    if module == "production":
        return {"GET": "produksi.read", "POST": "produksi.create", "PUT": "produksi.update", "DELETE": "produksi.delete"}.get(method)
    if module == "reject":
        return {"GET": "riject.read", "POST": "riject.create", "PUT": "riject.update", "DELETE": "riject.cancel"}.get(method)
    if module == "audit":
        return {"GET": "audit_log.read", "POST": "audit_log.create"}.get(method)
    return None


def _is_public(path: str) -> bool:
    if path in _PUBLIC_EXACT or path in _PUBLIC_AUTH or path in _PUBLIC_WEBHOOKS:
        return True
    return path.startswith(_PUBLIC_PREFIXES) or path.endswith("/health")


def _request_scope(request: Request) -> dict[str, str] | None:
    values = {
        key: str(request.query_params.get(key) or "").strip()
        for key in ("scope_type", "scope_key", "scope_value")
    }
    if not any(values.values()):
        return None
    if not all(values.values()):
        raise ValueError(
            "scope_type, scope_key, dan scope_value harus diisi lengkap."
        )
    return values


class AuthenticationSecurityMiddleware(BaseHTTPMiddleware):
    """Pintu authentication global untuk endpoint ERP HTTP."""

    async def dispatch(self, request: Request, call_next: Callable):
        if _is_public(request.url.path):
            return await call_next(request)

        token = request.headers.get("Authorization", "")
        session_id = request.headers.get("X-Session-ID")

        session = None
        if token.lower().startswith("bearer "):
            session = auth_service.validate_token(token[7:].strip())
        elif session_id:
            session = auth_service.validate_session(session_id)

        if session is None:
            return JSONResponse(
                status_code=401,
                content={"ok": False, "error": "Session/JWT wajib dan harus valid."},
            )

        supplied_user = request.headers.get("X-User-ID")
        if supplied_user and supplied_user.strip() != session.user_id:
            return JSONResponse(
                status_code=403,
                content={"ok": False, "error": "X-User-ID tidak sesuai dengan identitas session."},
            )

        headers = [(k, v) for k, v in request.scope["headers"] if k.lower() != b"x-user-id"]
        headers.append((b"x-user-id", session.user_id.encode("utf-8")))
        request.scope["headers"] = headers
        request.state.session = session
        request.state.user_id = session.user_id

        permission = _permission_for(request.url.path, request.method)
        if permission:
            try:
                authorization.check(
                    session.user_id,
                    permission,
                    scope=_request_scope(request),
                )
            except ValueError as exc:
                return JSONResponse(
                    status_code=400,
                    content={"ok": False, "error": str(exc)},
                )
            except PermissionError as exc:
                return JSONResponse(status_code=403, content={"ok": False, "error": str(exc)})

        return await call_next(request)