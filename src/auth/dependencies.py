# /home/nitesane98/Documents/Sistadim-ERP/src/auth/dependencies.py
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import Depends, Header, HTTPException, Request

from src.auth.auth_service import AuthService
from src.auth.authorization import Authorization
from src.auth.session import Session
from src.auth.runtime import auth_service, authorization


_sessions: AuthService = auth_service
_authz: Authorization = authorization


def _bearer_token(authorization_header: str | None) -> str | None:
    value = str(authorization_header or "").strip()
    if not value:
        return None
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def current_session(
    authorization_header: str | None = Header(default=None, alias="Authorization"),
    x_session_id: str | None = Header(default=None),
) -> Session:
    """Validasi session server; Bearer JWT adalah mekanisme utama."""
    session = None
    token = _bearer_token(authorization_header)
    if token:
        session = _sessions.validate_token(token)
    elif x_session_id:
        session = _sessions.validate_session(x_session_id)

    if session is None:
        raise HTTPException(status_code=401, detail="Session/JWT wajib dan harus valid.")
    return session


def require_permission(
    permission_code: str,
    *,
    scope: dict[str, str] | None = None,
    scope_resolver: Callable[[Request, Session], dict[str, str] | None] | None = None,
):
    """Dependency canonical: User -> Role -> Permission -> Scope."""
    code = str(permission_code or "").strip()
    if not code:
        raise ValueError("permission_code wajib diisi.")

    def dep(
        request: Request,
        session: Session = Depends(current_session),
    ) -> Session:
        target_scope = scope_resolver(request, session) if scope_resolver else scope
        try:
            _authz.check(session.user_id, code, scope=target_scope)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return session

    return dep


class AuthorizationDependency:
    """Compatibility wrapper; evaluasi tetap dilakukan oleh Authorization canonical."""

    def __init__(self, authorization: Authorization | None = None):
        self.authorization = authorization or _authz

    def require(self, user_id: str, permission_code: str, *, scope: dict[str, str] | None = None) -> None:
        self.authorization.check(user_id=user_id, permission_code=permission_code, scope=scope)

    def allowed(self, user_id: str, permission_code: str, *, scope: dict[str, str] | None = None) -> bool:
        return self.authorization.can(user_id, permission_code, scope=scope)

    check = require
    can = allowed


__all__ = ["current_session", "require_permission", "AuthorizationDependency"]
