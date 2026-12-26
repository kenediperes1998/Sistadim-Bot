# /home/nitesane98/Documents/Sistadim-ERP/src/audit/audit_service.py
from __future__ import annotations

from datetime import datetime, timezone

from src.repositories.factory import repo


class AuditService:
    """
    Service pencatatan audit trail.

    Menyimpan event penting terkait authentication, authorization,
    dan perubahan entity ke worksheet `audit`.
    """

    def __init__(self):
        self.repository = repo("audit")

    def record(
        self,
        *,
        request_id,
        user_id,
        entity_type,
        entity_id,
        action,
        before_data=None,
        after_data=None,
        reason=None,
    ):
        payload = {
            "audit_id": (
                "AUD-"
                + datetime.now(timezone.utc).strftime(
                    "%Y%m%d%H%M%S%f"
                )
            ),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "request_id": str(request_id or "").strip(),
            "user_id": str(user_id or "").strip(),
            "entity_type": str(entity_type or "").strip(),
            "entity_id": str(entity_id or "").strip(),
            "action": str(action or "").strip(),
            "before_data": before_data or {},
            "after_data": after_data or {},
            "reason": str(reason or "").strip(),
        }
        return self.repository.create(payload)

    # Convenience wrappers untuk event auth/security.

    def record_login_success(self, *, user_id: str, request_id=None):
        return self.record(
            request_id=request_id,
            user_id=user_id,
            entity_type="AUTH",
            entity_id=user_id,
            action="LOGIN_SUCCESS",
        )

    def record_login_failure(
        self, *, username: str, request_id=None, reason: str = ""
    ):
        return self.record(
            request_id=request_id,
            user_id="",
            entity_type="AUTH",
            entity_id=str(username or "").strip(),
            action="LOGIN_FAILURE",
            reason=reason,
        )

    def record_logout(self, *, user_id: str, request_id=None):
        return self.record(
            request_id=request_id,
            user_id=user_id,
            entity_type="AUTH",
            entity_id=user_id,
            action="LOGOUT",
        )

    def record_permission_denied(
        self,
        *,
        user_id: str,
        permission_code: str,
        request_id=None,
    ):
        return self.record(
            request_id=request_id,
            user_id=user_id,
            entity_type="AUTHORIZATION",
            entity_id=permission_code,
            action="PERMISSION_DENIED",
        )