# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/client.py
from __future__ import annotations

import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import quote

from src.whatsapp.interactive import (
    ListSection,
    ReplyButton,
    build_keyboard_text,
)

logger = logging.getLogger(__name__)


class WhatsAppAPIError(RuntimeError):
    """Raised when OpenWA cannot accept or complete a WhatsApp operation."""


class WhatsAppClient:
    """OpenWA REST API adapter (hybrid buttons / list / text).

    - send_buttons: Reply Buttons native (maks 3). Fail-soft → teks.
    - send_list   : List Message native (maks 10 row). Fail-soft → teks.
    - send_message: teks biasa (dipakai sebagai fallback).
    """

    def __init__(
        self,
        api_key: str | None = None,
        session_id: str | None = None,
        base_url: str | None = None,
        timeout: int | float | None = None,
    ):
        self.api_key = (
            api_key if api_key is not None else os.getenv("OPENWA_API_KEY", "")
        )
        self.session_id = (
            session_id
            if session_id is not None
            else os.getenv("OPENWA_SESSION_ID")
        )
        self.base_url = (
            base_url or os.getenv("OPENWA_BASE_URL", "http://localhost:2785")
        ).rstrip("/")
        self.timeout = (
            timeout
            if timeout is not None
            else float(os.getenv("OPENWA_TIMEOUT", "30"))
        )

    # ---------------- config / transport ----------------
    @staticmethod
    def normalize_chat_id(recipient: str) -> str:
        value = str(recipient or "").strip()
        if not value:
            raise ValueError("Nomor WhatsApp wajib diisi.")
        if (
            value.endswith("@g.us")
            or value.endswith("@c.us")
            or value.endswith("@lid")
        ):
            return value
        digits = "".join(ch for ch in value if ch.isdigit())
        if not digits:
            raise ValueError("Nomor WhatsApp tidak valid.")
        if digits.startswith("0"):
            digits = "62" + digits[1:]
        elif digits.startswith("8"):
            digits = "62" + digits
        return f"{digits}@c.us"

    def _require_config(self) -> None:
        if not self.api_key:
            raise WhatsAppAPIError("OPENWA_API_KEY belum dikonfigurasi.")
        if not self.session_id:
            raise WhatsAppAPIError("OPENWA_SESSION_ID belum dikonfigurasi.")

    def _request(
        self, method: str, path: str, payload: dict | None = None
    ) -> dict:
        self._require_config()
        url = f"{self.base_url}/{path.lstrip('/')}"
        body = None
        headers = {"Accept": "application/json", "X-API-Key": self.api_key}
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=body, headers=headers, method=method.upper())
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
                if not raw:
                    return {"status": "ok", "http_status": response.status}
                try:
                    result = json.loads(raw)
                except json.JSONDecodeError:
                    return {
                        "status": "ok",
                        "http_status": response.status,
                        "raw": raw,
                    }
                if isinstance(result, dict):
                    result.setdefault("http_status", response.status)
                return result if isinstance(result, dict) else {"data": result}
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise WhatsAppAPIError(
                f"OpenWA API error {exc.code}: {detail[:1000]}"
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise WhatsAppAPIError(f"Gagal menghubungi OpenWA: {exc}") from exc

    # ---------------- Fallback helpers ----------------
    @staticmethod
    def _is_endpoint_missing(exc: Exception) -> bool:
        text = str(exc)
        for code in (" 404", " 405", " 501"):
            if code in text:
                return True
        return False

    # ---------------- Public ----------------
    def resolve_contact_phone(self, contact_id: str) -> str:
        value = str(contact_id or "").strip()
        if not value.lower().endswith("@lid"):
            return value
        result = self._request(
            "GET",
            f"/api/sessions/{self.session_id}/contacts/"
            f"{quote(value, safe='')}/phone",
        )

        def find_phone(obj):
            if isinstance(obj, dict):
                for key in (
                    "phone", "phone_number", "number",
                    "senderPhone", "sender_phone",
                ):
                    if obj.get(key):
                        return str(obj[key]).strip()
                for item in obj.values():
                    found = find_phone(item)
                    if found:
                        return found
            elif isinstance(obj, list):
                for item in obj:
                    found = find_phone(item)
                    if found:
                        return found
            return ""

        return find_phone(result)

    def send_message(self, recipient: str, message: str) -> dict:
        chat_id = self.normalize_chat_id(recipient)
        text = str(message or "")
        if not text.strip():
            raise ValueError("Pesan WhatsApp tidak boleh kosong.")
        result = self._request(
            "POST",
            f"/api/sessions/{self.session_id}/messages/send-text",
            {"chatId": chat_id, "text": text},
        )
        return {
            "status": "sent", "mode": "text",
            "to": chat_id, "message": text, "provider": result,
        }

    def send_buttons(
        self,
        recipient: str,
        body: str,
        buttons: list[ReplyButton],
        *,
        header: str | None = None,
        footer: str | None = None,
    ) -> dict:
        chat_id = self.normalize_chat_id(recipient)
        payload = self._build_buttons_payload(
            chat_id, body, buttons, header, footer,
        )
        try:
            result = self._request(
                "POST",
                f"/api/sessions/{self.session_id}/messages/send-buttons",
                payload,
            )
            return {
                "status": "sent", "mode": "buttons",
                "to": chat_id, "provider": result,
            }
        except WhatsAppAPIError as exc:
            if not self._is_endpoint_missing(exc):
                raise
            logger.warning(
                "Button endpoint tidak didukung, fallback teks: %s", exc,
            )
            return self._buttons_text_fallback(chat_id, body, buttons)

    def send_list(
        self,
        recipient: str,
        body: str,
        button_text: str,
        sections: list[ListSection],
        *,
        header: str | None = None,
        footer: str | None = None,
    ) -> dict:
        chat_id = self.normalize_chat_id(recipient)
        payload = self._build_list_payload(
            chat_id, body, button_text, sections, header, footer,
        )
        try:
            result = self._request(
                "POST",
                f"/api/sessions/{self.session_id}/messages/send-list",
                payload,
            )
            return {
                "status": "sent", "mode": "list",
                "to": chat_id, "provider": result,
            }
        except WhatsAppAPIError as exc:
            if not self._is_endpoint_missing(exc):
                raise
            logger.warning(
                "List endpoint tidak didukung, fallback teks: %s", exc,
            )
            return self._list_text_fallback(chat_id, body, sections)

    # ---------------- Payload / fallback ----------------
    @staticmethod
    def _build_buttons_payload(
        chat_id: str,
        body: str,
        buttons: list[ReplyButton],
        header: str | None,
        footer: str | None,
    ) -> dict:
        items = []
        for b in (buttons or [])[:3]:
            items.append({
                "id": str(getattr(b, "id", "") or "").strip(),
                "text": str(getattr(b, "text", "") or "").strip()[:20],
            })
        payload: dict = {
            "chatId": chat_id, "text": str(body or ""), "buttons": items,
        }
        if header:
            payload["header"] = str(header)
        if footer:
            payload["footer"] = str(footer)
        return payload

    @staticmethod
    def _build_list_payload(
        chat_id: str,
        body: str,
        button_text: str,
        sections: list[ListSection],
        header: str | None,
        footer: str | None,
    ) -> dict:
        normalized = []
        total = 0
        for section in (sections or []):
            rows = []
            for row in (getattr(section, "rows", ()) or ()):
                if total >= 10:
                    break
                rows.append({
                    "id": str(getattr(row, "id", "") or "").strip(),
                    "title": str(getattr(row, "title", "") or "").strip()[:24],
                    "description": str(
                        getattr(row, "description", "") or ""
                    ).strip()[:72],
                })
                total += 1
            if rows:
                normalized.append({
                    "title": str(getattr(section, "title", "") or ""),
                    "rows": rows,
                })
            if total >= 10:
                break
        payload: dict = {
            "chatId": chat_id,
            "text": str(body or ""),
            "buttonText": str(button_text or "Pilih")[:20],
            "sections": normalized,
        }
        if header:
            payload["header"] = str(header)
        if footer:
            payload["footer"] = str(footer)
        return payload

    def _buttons_text_fallback(
        self, chat_id: str, body: str, buttons: list[ReplyButton],
    ) -> dict:
        lines = [str(body or "").rstrip(), ""]
        for i, b in enumerate(buttons or [], 1):
            lines.append(f"{i}. {getattr(b, 'text', '')}")
        lines.append("")
        lines.append("Balas dengan nomor pilihan.")
        return self.send_message(chat_id, "\n".join(lines))

    def _list_text_fallback(
        self, chat_id: str, body: str, sections: list[ListSection],
    ) -> dict:
        lines = [str(body or "").rstrip(), ""]
        idx = 1
        for section in (sections or []):
            for row in (getattr(section, "rows", ()) or ()):
                lines.append(f"{idx}. {getattr(row, 'title', '')}")
                idx += 1
        lines.append("")
        lines.append("Balas dengan nomor pilihan.")
        return self.send_message(chat_id, "\n".join(lines))

    # ---------------- Session helpers ----------------
    def get_session(self) -> dict:
        return self._request("GET", f"/api/sessions/{self.session_id}")

    def start_session(self) -> dict:
        return self._request(
            "POST", f"/api/sessions/{self.session_id}/start"
        )

    def stop_session(self) -> dict:
        return self._request(
            "POST", f"/api/sessions/{self.session_id}/stop"
        )

    def get_qr(self) -> dict:
        return self._request("GET", f"/api/sessions/{self.session_id}/qr")
