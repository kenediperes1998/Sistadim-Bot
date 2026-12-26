# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/webhook.py
"""OpenWA webhook verifier and inbound message parser.

"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WhatsAppEvent:
    sender: str
    text: str
    phone_number: str | None = None
    provider_sender: str | None = None
    message_id: str | None = None
    timestamp: str | None = None
    message_type: str | None = None
    session_id: str | None = None
    idempotency_key: str | None = None
    is_group: bool = False
    from_me: bool = False
    raw: dict[str, Any] | None = None
    button_id: str | None = None
    list_row_id: str | None = None


class WhatsAppWebhook:
    """OpenWA webhook verifier and inbound message parser."""

    MESSAGE_EVENT = "message.received"

    _TEXT_TYPES = {"text", "chat", ""}
    _BUTTON_TYPES = {
        "buttons_response", "buttonsresponse", "button_response",
        "interactive_button_reply", "button",
    }
    _LIST_TYPES = {
        "list_response", "listresponse", "list_reply",
        "interactive_list_reply", "list",
    }

    def __init__(self, secret: str | None = None):
        self.secret = (
            secret if secret is not None
            else os.getenv("OPENWA_WEBHOOK_SECRET", "")
        )

    # ------------------------------------------------------------------
    # [FIX-WEBHOOK-AUTH-MODE] Verifikasi autentikasi webhook OpenWA.
    # ------------------------------------------------------------------
    def verify_signature(
        self,
        raw_body: bytes,
        webhook_secret: str | None = None,
        hmac_signature: str | None = None,
    ) -> bool:
        """[FIX-WEBHOOK-AUTH-MODE] Verifikasi autentikasi webhook OpenWA.

        Mode diambil dari `settings.openwa_webhook_auth_mode`:

          - "secret" (default): perilaku lama.
              * Bila `OPENWA_WEBHOOK_SECRET` kosong & `APP_ENV` production
                → False (fail-closed).
              * Bila secret ada → cocokkan header secret atau HMAC.

          - "none": terima semua webhook tanpa verifikasi. WAJIB hanya
            dipakai bila endpoint diekspos via tunnel privat (URL tidak
            dipublikasikan) — bukan pada host publik.

        Data-driven: OpenWA versi saat ini tidak mengekspos field
        `secret` pada registrasi webhook
        (lihat src/integrations/openwa_client.py::webhooks()), sehingga
        tidak memungkinkan header secret dikirim oleh OpenWA maupun
        di-inject via Cloudflare Transform Rules pada Quick Tunnel.
        """
        mode = "secret"
        try:
            from src.config.settings import settings
            mode = str(
                getattr(
                    settings, "openwa_webhook_auth_mode", "secret",
                ) or "secret"
            ).strip().lower()
        except Exception:  # noqa: BLE001
            mode = "secret"

        if mode == "none":
            logger.warning(
                "WEBHOOK-AUTH-MODE='none': menerima webhook tanpa "
                "verifikasi. Hanya aman bila endpoint hanya diekspos "
                "via tunnel privat."
            )
            return True

        # --- perilaku lama (mode "secret") ---
        if not self.secret:
            if os.getenv("APP_ENV", "production").lower() in {
                "production", "prod",
            }:
                return False
            return True
        if webhook_secret is not None:
            return hmac.compare_digest(
                str(webhook_secret).strip(), self.secret,
            )
        if not hmac_signature:
            return False
        expected = "sha256=" + hmac.new(
            self.secret.encode("utf-8"), raw_body, hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, hmac_signature.strip())

    # ------------------------------------------------------------------
    # Internal helpers — tidak berubah dari codebase asli.
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_sender(sender: str) -> str:
        value = str(sender or "").strip()
        if value.endswith("@c.us"):
            return value[:-5]
        return value

    @staticmethod
    def _first_nonempty(*values: Any) -> str:
        for value in values:
            if value is None:
                continue
            text = str(value).strip()
            if text:
                return text
        return ""

    @staticmethod
    def _message_type(message: dict[str, Any]) -> str:
        return str(
            message.get("type")
            or message.get("messageType")
            or message.get("message_type")
            or ""
        ).strip().lower()

    # ------------------------------------------------------------------
    # [NLP/NLG INTEGRATION] Normalisasi payload tombol/list → teks.
    #
    # Kontrak: string yang dihasilkan HARUS sama dengan label yang
    # diharapkan `command_handler.handle()` (mis. "1", "YA", "menu").
    # Karena itu tombol/list id WAJIB diisi oleh pemanggil dengan
    # string tersebut. Tidak ada tebakan.
    # ------------------------------------------------------------------
    @classmethod
    def _extract_interactive_text(
        cls,
        message: dict[str, Any],
        mtype: str,
    ) -> tuple[str, str | None, str | None]:
        """Return (text, button_id, list_row_id)."""
        if mtype in cls._BUTTON_TYPES:
            button_id = cls._first_nonempty(
                message.get("buttonId"),
                message.get("button_id"),
                (message.get("button") or {}).get("id")
                if isinstance(message.get("button"), dict) else None,
                (message.get("interactive") or {}).get("button_reply", {}).get("id")
                if isinstance(message.get("interactive"), dict) else None,
            )
            button_text = cls._first_nonempty(
                message.get("buttonText"),
                message.get("button_text"),
                (message.get("button") or {}).get("text")
                if isinstance(message.get("button"), dict) else None,
                (message.get("interactive") or {}).get("button_reply", {}).get("title")
                if isinstance(message.get("interactive"), dict) else None,
            )
            # Prioritas: id → text (agar id numerik menu tetap valid)
            normalized = button_id or button_text
            return normalized, button_id or None, None

        if mtype in cls._LIST_TYPES:
            row_id = cls._first_nonempty(
                message.get("listRowId"),
                message.get("list_row_id"),
                (message.get("list") or {}).get("id")
                if isinstance(message.get("list"), dict) else None,
                (message.get("interactive") or {}).get("list_reply", {}).get("id")
                if isinstance(message.get("interactive"), dict) else None,
            )
            row_title = cls._first_nonempty(
                message.get("listRowTitle"),
                message.get("list_row_title"),
                (message.get("list") or {}).get("title")
                if isinstance(message.get("list"), dict) else None,
                (message.get("interactive") or {}).get("list_reply", {}).get("title")
                if isinstance(message.get("interactive"), dict) else None,
            )
            normalized = row_id or row_title
            return normalized, None, row_id or None

        return "", None, None

    # ------------------------------------------------------------------
    # Parser inbound event.
    # ------------------------------------------------------------------
    def parse(self, payload: Any) -> WhatsAppEvent | None:
        if not isinstance(payload, dict):
            raise TypeError("Payload WhatsApp harus berupa dictionary.")

        event_type = str(payload.get("event") or "").strip().lower()
        if event_type != self.MESSAGE_EVENT:
            return None

        data = payload.get("data")
        message: dict[str, Any] | None = (
            data if isinstance(data, dict) else None
        )
        if message is None:
            envelope_payload = payload.get("payload")
            if isinstance(envelope_payload, dict):
                candidate = envelope_payload.get("message")
                if isinstance(candidate, dict):
                    message = candidate
                elif isinstance(envelope_payload.get("data"), dict):
                    message = envelope_payload["data"]
        if message is None:
            return None

        from_me = bool(message.get("fromMe") or message.get("from_me"))
        if from_me:
            return None

        message_type = self._message_type(message)

        # ---------------- [NLP/NLG INTEGRATION] tombol/list ----------------
        button_id: str | None = None
        list_row_id: str | None = None
        text = ""
        if message_type in self._BUTTON_TYPES or message_type in self._LIST_TYPES:
            text, button_id, list_row_id = self._extract_interactive_text(
                message, message_type,
            )
            if not text:
                return None
        else:
            # Perilaku lama: text/chat (+ tipe kosong dengan body).
            text = self._first_nonempty(
                message.get("body"),
                message.get("caption"),
                message.get("text"),
            )
            if not text:
                return None
            if message_type and message_type not in self._TEXT_TYPES:
                return None

        provider_sender = self._first_nonempty(
            message.get("from"),
            message.get("sender"),
            message.get("senderId"),
            message.get("chatId"),
        )
        is_group = bool(message.get("isGroup") or message.get("isGroupMsg"))
        identity_sender = provider_sender
        if is_group:
            identity_sender = self._first_nonempty(
                message.get("author"),
                message.get("sender"),
                provider_sender,
            )

        sender = self._normalize_sender(identity_sender)
        phone_number = self._first_nonempty(
            message.get("senderPhone"),
            message.get("senderPn"),
            message.get("phoneNumber"),
            message.get("phone_number"),
            (message.get("contact") or {}).get("phone")
            if isinstance(message.get("contact"), dict) else None,
        )
        if not sender:
            return None

        return WhatsAppEvent(
            sender=sender,
            text=text,
            phone_number=phone_number or None,
            provider_sender=provider_sender or sender,
            message_id=self._first_nonempty(
                message.get("id"),
                message.get("messageId"),
                payload.get("messageId"),
            ) or None,
            timestamp=self._first_nonempty(
                message.get("timestamp"), payload.get("timestamp"),
            ) or None,
            message_type=message_type or None,
            session_id=self._first_nonempty(
                payload.get("sessionId"), payload.get("session_id"),
            ) or None,
            idempotency_key=self._first_nonempty(
                payload.get("idempotencyKey"), payload.get("idempotency_key"),
            ) or None,
            is_group=is_group,
            from_me=from_me,
            raw=payload,
            button_id=button_id,
            list_row_id=list_row_id,
        )

    def receive(self, payload: Any) -> str:
        event = self.parse(payload)
        return "" if event is None else event.text


__all__ = ["WhatsAppWebhook", "WhatsAppEvent"]