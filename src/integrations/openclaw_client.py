# /home/nitesane98/Documents/Sistadim-ERP/src/integrations/openclaw_client.py
"""Client eksternal → FastAPI NLU hybrid (namespace /nlu/hybrid).

Sebelumnya menargetkan ``/openclaw/nlu``. Sejak refactor, namespace
tersebut dihapus dan endpoint canonical menjadi ``/nlu/hybrid``.
Kelas ini TIDAK berubah namanya (agar impor lama tidak putus); ia
sekarang adalah klien generik untuk NLU hybrid.
"""
from __future__ import annotations

import json
import os
from urllib import error, request
from typing import Any


class OpenClawBackendError(RuntimeError):
    """Raised when the FastAPI NLU adapter rejects a request."""


class OpenClawBackendClient:
    """Client eksternal → FastAPI NLU hybrid.

    Klien mengirim teks; FastAPI menjalankan pipeline L1-L4
    (deterministik + Claude) dan mengembalikan intent terstruktur.
    Klien ini TIDAK menyentuh PostgreSQL, Google Sheets, atau
    Apps Script; FastAPI tetap satu-satunya otoritas ERP.
    """

    def __init__(
        self,
        base_url: str | None = None,
        service_secret: str | None = None,
        openclaw_secret: str | None = None,
        auth_header: str | None = None,
        timeout: float = 30,
    ):
        self.base_url = (
            base_url or os.getenv("CHATBOT_MPA_API_URL", "http://127.0.0.1:8000")
        ).rstrip("/")
        # Nama lama (openclaw_secret) tetap didukung sebagai alias.
        self.service_secret = (
            service_secret
            or openclaw_secret
            or os.getenv("SERVICE_SHARED_SECRET", "")
            or os.getenv("OPENCLAW_SHARED_SECRET", "")
        ).strip()
        self.auth_header = (
            auth_header or os.getenv("OPENCLAW_FASTAPI_AUTH", "")
        ).strip()
        self.timeout = max(float(timeout), 1.0)

    def classify(
        self,
        *,
        text: str,
        context: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Jalankan NLU hybrid atas ``text``.

        Return envelope server:
            ``{"ok": bool, "message": str, "data": {...}}``.
        ``data.result`` berisi ``NLUResult.to_dict()``.
        """
        if not self.service_secret:
            raise OpenClawBackendError(
                "SERVICE_SHARED_SECRET belum dikonfigurasi."
            )
        if not self.auth_header:
            raise OpenClawBackendError(
                "OPENCLAW_FASTAPI_AUTH belum dikonfigurasi; gunakan Bearer JWT "
                "atau X-Session-ID pada gateway."
            )

        clean_text = str(text or "").strip()
        if not clean_text:
            raise OpenClawBackendError("text wajib diisi.")

        payload: dict[str, Any] = {"text": clean_text}
        if context:
            payload["context"] = dict(context)
        if request_id:
            payload["request_id"] = str(request_id).strip()

        headers = {
            "Content-Type": "application/json",
            # Header canonical baru; alias X-OpenClaw-Secret tetap
            # diterima server untuk kompatibilitas.
            "X-Service-Secret": self.service_secret,
        }
        if self.auth_header.lower().startswith(("bearer ", "session ")):
            scheme, value = self.auth_header.split(" ", 1)
            headers["Authorization" if scheme.lower() == "bearer" else "X-Session-ID"] = value
        else:
            headers["Authorization"] = f"Bearer {self.auth_header}"

        req = request.Request(
            f"{self.base_url}/nlu/hybrid",   # ← endpoint baru
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (error.HTTPError, error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise OpenClawBackendError(
                "FastAPI NLU adapter tidak tersedia."
            ) from exc
        if not isinstance(result, dict):
            raise OpenClawBackendError("Response FastAPI NLU tidak valid.")
        return result


__all__ = ["OpenClawBackendClient", "OpenClawBackendError"]