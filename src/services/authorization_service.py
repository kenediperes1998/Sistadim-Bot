# /home/nitesane98/Documents/Sistadim-ERP/src/services/authorization_service.py
from __future__ import annotations

from src.auth.authorization import Authorization


class AuthorizationService:
    """Facade kompatibilitas; keputusan berasal dari Authorization canonical."""

    @staticmethod
    def _authorization() -> Authorization:
        from src.auth.runtime import authorization
        return authorization

    @classmethod
    def allowed(
        cls,
        user_id: str,
        permission: str,
        *,
        scope: dict[str, str] | None = None,
    ) -> bool:
        if not user_id or not permission:
            return False
        return cls._authorization().can(
            user_id, permission, scope=scope
        )

    @classmethod
    def require(
        cls,
        user_id: str,
        permission: str,
        *,
        scope: dict[str, str] | None = None,
    ) -> None:
        if not user_id or not permission:
            raise ValueError("User ID and permission are required")
        cls._authorization().check(
            user_id, permission, scope=scope
        )
