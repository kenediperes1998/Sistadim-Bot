# /home/nitesane98/Documents/Sistadim-ERP/src/ai/claude_client.py
"""HTTP client REST untuk Claude (Anthropic Messages API).

Modul ini adalah satu-satunya jalur akses ke Claude API.

Kontrak publik (dipertahankan identik dari versi lama):
    - generate_text(prompt: str) -> str
    - generate_json(prompt: str) -> dict[str, Any]

Referensi API Anthropic (data-driven dari dokumentasi resmi):
    - Endpoint : POST https://api.anthropic.com/v1/messages
    - Header   : "x-api-key: <key>", "anthropic-version: 2023-06-01",
                 "Content-Type: application/json"
    - Body     : {"model", "max_tokens", "messages":[{"role":"user","content"}]}
    - Response : {"content":[{"type":"text","text":"..."}, ...]}

Konfigurasi via `src.config.settings` (single source of truth):
    claude_api_key, claude_model, claude_timeout,
    claude_max_tokens, claude_api_version.

Retry eksponensial untuk HTTP 429/5xx.

Catatan: klien ini sinkron (urllib). FastAPI route yang memanggilnya WAJIB
menjalankannya di threadpool (lihat `api/routes/nlu_hybrid.py`) agar tidak
memblokir event loop.
"""
from __future__ import annotations

import json
import logging
import os
import random
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "claude-sonnet-4-5"
_DEFAULT_TIMEOUT = 30
_DEFAULT_MAX_TOKENS = 4096
_DEFAULT_API_VERSION = "2023-06-01"

_ANTHROPIC_ENDPOINT = "https://api.anthropic.com/v1/messages"

_RETRY_ATTEMPTS = 3
_BACKOFF_BASE = 1.0
_BACKOFF_MAX = 8.0
_BACKOFF_JITTER = (0.8, 1.2)


class ClaudeError(RuntimeError):
    """Error dari Claude API (HTTP, transport, atau parsing)."""


def _resolve_setting(name: str, fallback: str) -> str:
    """Baca konfigurasi dari `src.config.settings` (single source of truth)."""
    try:
        from src.config.settings import settings
        value = getattr(settings, name, None)
        if value is not None and str(value).strip():
            return str(value).strip()
    except Exception:  # noqa: BLE001
        pass
    return os.getenv(name.upper(), fallback).strip()


class ClaudeClient:
    """REST client Anthropic Claude; menjaga AI terpisah dari business/data layer."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: int | None = None,
        max_tokens: int | None = None,
        api_version: str | None = None,
    ):
        self.api_key = (
            api_key
            if api_key is not None
            else _resolve_setting("claude_api_key", os.getenv("CLAUDE_API_KEY", ""))
        ).strip()
        self.model = (
            model
            if model is not None
            else _resolve_setting("claude_model", _DEFAULT_MODEL)
        ).strip()
        self.timeout = int(
            timeout
            if timeout is not None
            else _resolve_setting("claude_timeout", str(_DEFAULT_TIMEOUT))
        )
        self.max_tokens = int(
            max_tokens
            if max_tokens is not None
            else _resolve_setting("claude_max_tokens", str(_DEFAULT_MAX_TOKENS))
        )
        self.api_version = (
            api_version
            if api_version is not None
            else _resolve_setting("claude_api_version", _DEFAULT_API_VERSION)
        ).strip()

        if not self.api_key:
            raise ClaudeError("CLAUDE_API_KEY belum diset")
        if not self.model:
            raise ClaudeError("CLAUDE_MODEL belum diset")
        if self.max_tokens <= 0:
            raise ClaudeError("CLAUDE_MAX_TOKENS harus > 0")

    # ------------------------------------------------------------------
    # HTTP layer
    # ------------------------------------------------------------------
    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            # Claude: API key di header "x-api-key", bukan query string.
            "x-api-key": self.api_key,
            "anthropic-version": self.api_version,
        }

        attempt = 0
        while True:
            attempt += 1
            req = Request(
                _ANTHROPIC_ENDPOINT, data=data, headers=headers, method="POST"
            )
            try:
                with urlopen(req, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except HTTPError as exc:
                status = getattr(exc, "code", None)
                detail = exc.read().decode("utf-8", errors="replace")[:500]
                retriable = status == 429 or (
                    isinstance(status, int) and status >= 500
                )
                if not retriable or attempt >= _RETRY_ATTEMPTS:
                    raise ClaudeError(f"Claude HTTP {status}: {detail}") from exc
                delay = min(_BACKOFF_BASE * (2 ** (attempt - 1)), _BACKOFF_MAX)
                delay *= random.uniform(*_BACKOFF_JITTER)
                logger.warning(
                    "Claude HTTP %s attempt=%d/%d retry dalam %.1fs",
                    status, attempt, _RETRY_ATTEMPTS - 1, delay,
                )
                time.sleep(delay)
            except URLError as exc:
                raise ClaudeError(f"Claude connection error: {exc.reason}") from exc
            except TimeoutError as exc:
                raise ClaudeError("Claude request timeout.") from exc
            except json.JSONDecodeError as exc:
                raise ClaudeError("Response Claude bukan JSON yang valid.") from exc

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def generate_text(self, prompt: str) -> str:
        if not str(prompt or "").strip():
            raise ClaudeError("Prompt Claude tidak boleh kosong.")

        payload = self._post({
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": [{"role": "user", "content": str(prompt)}],
        })

        try:
            content = payload["content"]
            text = "".join(
                str(part.get("text", ""))
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            ).strip()
        except (KeyError, TypeError) as exc:
            raise ClaudeError(
                "Response Claude tidak memiliki content yang valid."
            ) from exc

        if not text:
            raise ClaudeError("Claude mengembalikan response kosong.")
        return text

    def generate_json(self, prompt: str) -> dict[str, Any]:
        text = self.generate_text(prompt)
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.startswith("json"):
                cleaned = cleaned[4:].strip()
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ClaudeError("Output Claude bukan JSON valid.") from exc
        if not isinstance(data, dict):
            raise ClaudeError("Output Claude harus berupa object JSON.")
        return data

    # ------------------------------------------------------------------
    # [A.1] Dynamic Tool Use — additive; kontrak lama tidak berubah.
    # ------------------------------------------------------------------
    def generate_with_tools(
        self,
        prompt: str,
        tools: list[dict[str, Any]],
        *,
        system: str | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        """Kirim prompt dengan daftar tools. Return parsed content blocks.

        Return:
            {"text": str | None,
             "tool_uses": [{"id", "name", "input"}, ...],
             "stop_reason": str}
        """
        if not str(prompt or "").strip():
            raise ClaudeError("Prompt Claude tidak boleh kosong.")
        if not isinstance(tools, list) or not tools:
            raise ClaudeError("tools wajib list tidak kosong.")

        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": int(max_tokens or self.max_tokens),
            "messages": [{"role": "user", "content": str(prompt)}],
            "tools": tools,
        }
        if system:
            body["system"] = str(system)

        payload = self._post(body)
        text_parts: list[str] = []
        tool_uses: list[dict[str, Any]] = []
        try:
            for block in payload.get("content", []) or []:
                if not isinstance(block, dict):
                    continue
                btype = str(block.get("type") or "")
                if btype == "text":
                    text_parts.append(str(block.get("text") or ""))
                elif btype == "tool_use":
                    tool_uses.append({
                        "id": str(block.get("id") or ""),
                        "name": str(block.get("name") or ""),
                        "input": block.get("input") or {},
                    })
        except Exception as exc:  # noqa: BLE001
            raise ClaudeError(
                f"Respons Claude tidak valid: {exc}"
            ) from exc

        return {
            "text": "\n".join(p for p in text_parts if p).strip() or None,
            "tool_uses": tool_uses,
            "stop_reason": str(payload.get("stop_reason") or ""),
        }


__all__ = ["ClaudeClient", "ClaudeError"]