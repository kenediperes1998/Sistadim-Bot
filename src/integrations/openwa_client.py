# /home/nitesane98/Documents/Sistadim-ERP/src/integrations/openwa_client.py
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import urllib.parse
from typing import Any

from dotenv import load_dotenv
from src.core.exceptions import GatewayError

load_dotenv()


class OpenWAClient:
    """OpenWA REST client. API key is used only for OpenWA, never for Google Sheets."""

    def __init__(self, base_url=None, api_key=None, session_id=None, timeout=None):
        self.base_url = (base_url or os.getenv("OPENWA_BASE_URL") or "http://localhost:2785").strip().rstrip("/")
        self.api_key = api_key or os.getenv("OPENWA_API_KEY")
        self.session_id = session_id or os.getenv("OPENWA_SESSION_ID")
        raw = timeout if timeout is not None else os.getenv("OPENWA_TIMEOUT", "30")
        try:
            self.timeout = float(raw)
        except (TypeError, ValueError) as exc:
            raise GatewayError("OPENWA_TIMEOUT harus berupa angka.") from exc
        if not self.base_url:
            raise GatewayError("OPENWA_BASE_URL belum dikonfigurasi.")
        if not self.api_key:
            raise GatewayError("OPENWA_API_KEY belum dikonfigurasi.")
        if not self.session_id:
            raise GatewayError("OPENWA_SESSION_ID belum dikonfigurasi.")

    def _request(self, method: str, path: str, payload: Any = None):
        url = f"{self.base_url}/api/{path.lstrip('/')}"
        data = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
        headers = {"X-API-Key": self.api_key}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            raise GatewayError(f"OpenWA HTTP {exc.code}: {detail[:500]}") from exc
        except urllib.error.URLError as exc:
            raise GatewayError(f"OpenWA tidak dapat diakses: {exc.reason}") from exc
        except OSError as exc:
            raise GatewayError(f"OpenWA tidak dapat diakses: {exc}") from exc
        if not raw:
            return {}
        try:
            return json.loads(raw.decode())
        except json.JSONDecodeError:
            return {"raw": raw.decode("utf-8", "replace")}

    def send_text(self, chat_id, text):
        return self._request(
            "POST",
            f"sessions/{self.session_id}/messages/send-text",
            {"chatId": chat_id, "text": str(text)[:4096]},
        )

    def resolve_phone(self, contact_id):
        """Resolve @lid/contact id to a phone number when OpenWA can map it."""
        encoded = urllib.parse.quote(str(contact_id), safe="")
        return self._request("GET", f"sessions/{self.session_id}/contacts/{encoded}/phone")

    def session_status(self):
        return self._request("GET", f"sessions/{self.session_id}")

    def webhooks(self):
        return self._request("GET", f"sessions/{self.session_id}/webhooks")
