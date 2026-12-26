# /home/nitesane98/Documents/Sistadim-ERP/src/auth/auth_service.py
"""[FIX-WRITE-INTERACTION] Setiap login/logout/auto-login via HTTP menulis
baris ke schema `security` PostgreSQL:

    - security.request     (satu baris per event)
    - security.chat_log    (direction=IN dan OUT)
    - security.output      (balasan sistem)
    - security.audit_log   (via AuditService)

Menggunakan `enqueue_request_*` dari `src.whatsapp.request_log` yang
merutekan write ke `PostgresGateway` (bukan Google Sheets).
"""
from __future__ import annotations

import logging
from typing import Any

from src.auth.authentication import Authentication
from src.auth.session import SessionManager
from src.auth.settings_loader import security_settings

logger = logging.getLogger(__name__)


def _record_auth_event(
    *,
    user_id: str,
    sender: str,
    action: str,
    text: str,
    response_text: str = "",
    status: str = "SUCCESS",
    error: str = "",
) -> None:
    """[FIX-WRITE-INTERACTION] Tulis satu event auth ke security schema.

    Memakai `enqueue_request_*` yang menulis ke PostgreSQL via
    `PostgresGateway`. Kegagalan TIDAK memblokir flow login — namun
    dicatat di log ERROR (bukan WARNING) agar terlihat.
    """
    try:
        from src.whatsapp.request_log import (
            enqueue_request_received,
            enqueue_request_processing,
            enqueue_request_final,
        )
    except Exception:  # noqa: BLE001
        logger.exception("Gagal import enqueue_request_* untuk audit auth.")
        return

    import uuid as _uuid
    request_id = f"AUTH-{action}-{_uuid.uuid4().hex[:16]}"

    try:
        enqueue_request_received(
            request_id=request_id,
            sender_phone=sender or "",
            text=text,
            message_id="",
            user_id=user_id,
        )
        enqueue_request_processing(
            request_id=request_id,
            sender_phone=sender or "",
            text=text,
            user_id=user_id,
            module="auth",
            action=action,
        )
        enqueue_request_final(
            request_id=request_id,
            sender_phone=sender or "",
            user_id=user_id,
            module="auth",
            action=action,
            status=status,
            text=text,
            response_text=response_text,
            error=error,
        )
    except Exception:  # noqa: BLE001
        logger.exception(
            "Gagal menulis audit auth ke security schema "
            "user=%s action=%s", user_id, action,
        )
        return

    # [FIX-WRITE-INTERACTION] Juga catat ke security.audit_log (tabel
    # audit terpisah) agar jalur HTTP terlihat di menu "Audit Log".
    try:
        from src.services.audit_service import AuditService
        AuditService().record(
            request_id=request_id,
            user_id=user_id,
            entity_type="AUTH",
            entity_id=user_id,
            action=action,
            before_data={},
            after_data={
                "sender": sender or "",
                "status": status,
                "response_excerpt": (response_text or "")[:200],
            },
            reason=f"HTTP {action} via AuthService.",
        )
    except Exception:  # noqa: BLE001
        logger.exception(
            "Gagal menulis security.audit_log user=%s action=%s",
            user_id, action,
        )


class AuthService:
    """Satu entry point untuk authentication/session lifecycle."""

    def __init__(
        self,
        authentication: Authentication | None = None,
        sessions: SessionManager | None = None,
        settings=None,
    ):
        self.settings = settings or security_settings
        self.authentication = authentication or Authentication(
            settings=self.settings,
        )
        self.sessions = sessions or SessionManager(
            settings=self.settings,
        )

    # ------------------------------------------------------------------ #
    # Password login
    # ------------------------------------------------------------------ #
    def login(
        self,
        username: str,
        password: str,
        sender: str | None = None,
    ) -> dict[str, Any]:
        username = str(username or "").strip()

        if not username:
            raise PermissionError("Username wajib diisi.")
        if not isinstance(password, str) or not password:
            raise PermissionError("Password wajib diisi.")

        user = self.authentication.authenticate_or_raise(
            username=username,
            password=password,
        )

        session = self.sessions.create(
            user=user,
            sender=sender,
        )

        # [FIX-WRITE-INTERACTION] Catat ke security.*
        _record_auth_event(
            user_id=session.user_id,
            sender=str(sender or "").strip(),
            action="LOGIN_SUCCESS",
            text=f"login user={username}",
            response_text=f"session_id={session.session_id}",
            status="SUCCESS",
        )

        return {
            "user": user,
            "session": session,
        }

    # ------------------------------------------------------------------ #
    # WhatsApp auto-login
    # ------------------------------------------------------------------ #
    def login_by_whatsapp(
        self,
        nomor_whatsapp: str,
        sender: str | None = None,
    ) -> dict[str, Any]:
        user = self.authentication.authenticate_by_whatsapp_or_raise(
            nomor_whatsapp=nomor_whatsapp,
        )

        normalized_sender = str(sender or nomor_whatsapp or "").strip()
        existing = self.sessions.get_by_sender(normalized_sender)
        if existing is not None and existing.user_id == str(user.get("user_id")):
            session = existing
        else:
            session = self.sessions.create(
                user=user,
                sender=normalized_sender,
            )

        # [FIX-WRITE-INTERACTION] Catat auto-login WhatsApp.
        _record_auth_event(
            user_id=session.user_id,
            sender=normalized_sender,
            action="LOGIN_BY_WHATSAPP",
            text=f"auto_login nomor={nomor_whatsapp}",
            response_text=f"session_id={session.session_id}",
            status="SUCCESS",
        )

        return {
            "user": user,
            "session": session,
        }

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    def logout(self, session_id: str) -> bool:
        session = self.sessions.get(session_id)
        revoked = self.sessions.revoke(session_id)
        if revoked and session is not None:
            # [FIX-WRITE-INTERACTION] Catat logout.
            _record_auth_event(
                user_id=session.user_id,
                sender=str(session.sender or "").strip(),
                action="LOGOUT",
                text=f"logout session_id={session_id}",
                response_text="",
                status="SUCCESS",
            )
        return revoked

    def logout_all(self, user_id: str) -> int:
        revoked = self.sessions.revoke_by_user(user_id)
        # [FIX-WRITE-INTERACTION] Catat logout-all (hanya bila ada sesi dicabut).
        if revoked > 0:
            _record_auth_event(
                user_id=str(user_id or ""),
                sender="",
                action="LOGOUT_ALL",
                text=f"logout_all revoked={revoked}",
                response_text="",
                status="SUCCESS",
            )
        return revoked

    def validate_session(self, session_id: str):
        return self.sessions.get(session_id)

    def validate_token(self, token: str):
        return self.sessions.get_by_token(token)

    def get_session_by_sender(self, sender: str | None):
        return self.sessions.get_by_sender(sender)

    def get_user(self, user_id: str):
        return self.authentication.get_user(user_id)