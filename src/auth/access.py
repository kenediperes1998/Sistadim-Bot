# /home/nitesane98/Documents/Sistadim-ERP/src/auth/access.py
from __future__ import annotations

from src.auth.authorization import Authorization
from src.auth.scope import ScopeAuthorization


class AccessManager:
    """Facade canonical untuk authorization User -> Role -> Permission -> Scope."""

    def __init__(self, authorization: Authorization | None = None, scope_authorization: ScopeAuthorization | None = None):
        if authorization is None:
            # Lazy import menghindari circular import dengan src.auth.runtime.
            from src.auth.runtime import authorization as canonical_authorization
            authorization = canonical_authorization
        self.authorization = authorization
        # Compatibility helper; ALLOW/DENY tetap diputuskan oleh Authorization.
        self.scope_authorization = scope_authorization or ScopeAuthorization()

    def can(
        self,
        user_id: str,
        permission_code: str,
        *,
        scope: dict[str, str] | None = None,
    ) -> bool:
        return self.authorization.can(
            user_id, permission_code, scope=scope
        )

    def require(
        self,
        user_id: str,
        permission_code: str,
        *,
        scope: dict[str, str] | None = None,
    ) -> None:
        self.authorization.check(
            user_id, permission_code, scope=scope
        )

    def can_with_scope(
        self,
        user_id: str,
        permission_code: str,
        scope_type: str,
        scope_key: str,
        scope_value: str,
    ) -> bool:
        return self.can(
            user_id,
            permission_code,
            scope={
                "scope_type": scope_type,
                "scope_key": scope_key,
                "scope_value": scope_value,
            },
        )

    def require_with_scope(
        self,
        user_id: str,
        permission_code: str,
        scope_type: str,
        scope_key: str,
        scope_value: str,
    ) -> None:
        self.require(
            user_id,
            permission_code,
            scope={
                "scope_type": scope_type,
                "scope_key": scope_key,
                "scope_value": scope_value,
            },
        )


__all__ = ["AccessManager"]
