# /home/nitesane98/Documents/Sistadim-ERP/src/auth/rbac.py
from __future__ import annotations

from dataclasses import dataclass

from src.auth.authorization import Authorization


@dataclass(frozen=True)
class PermissionCheck:
    allowed: bool
    reason: str


_ACTIVE_FLAGS = {"AKTIF", "ACTIVE", "1", "TRUE", "YA", "YES", "Y"}


class RBAC:
    """Facade RBAC; keputusan tetap berasal dari Authorization canonical."""

    def __init__(self, authorization: Authorization | None = None):
        if authorization is None:
            from src.auth.runtime import authorization as canonical_authorization
            authorization = canonical_authorization
        self.authorization = authorization

    def allowed(
        self,
        user_id: str,
        permission_code: str,
        *,
        scope: dict[str, str] | None = None,
    ) -> bool:
        try:
            return bool(
                self.authorization.can(
                    user_id, permission_code, scope=scope
                )
            )
        except Exception:
            return False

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

    def check(
        self,
        user_id: str,
        permission_code: str,
        *,
        scope: dict[str, str] | None = None,
    ) -> PermissionCheck:
        try:
            ok = self.allowed(
                user_id, permission_code, scope=scope
            )
            return PermissionCheck(
                ok, "granted" if ok else "denied"
            )
        except Exception as exc:
            return PermissionCheck(False, str(exc))

    def is_active_user(self, user: dict | None) -> bool:
        return (
            isinstance(user, dict)
            and str(user.get("status") or "").strip().upper()
            in _ACTIVE_FLAGS
        )

    def invalidate(self, user_id: str | None = None) -> None:
        # FIX (latency): Authorization kini menyimpan cache read-only bert-TTL;
        # invalidasi memastikan perubahan role/user langsung terlihat.
        self.authorization.invalidate(user_id)


rbac = RBAC()

__all__ = ["RBAC", "PermissionCheck", "rbac"]
