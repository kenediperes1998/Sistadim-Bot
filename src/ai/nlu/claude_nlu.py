# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/claude_nlu.py
"""L4 — Claude structured NLU + personal-assistant reply.

[FIX-PASSIVE-CLAUDE] Perubahan:
  1. `resolve()` / `resolve_async()` menerima argumen `history`
     (list of {role, text}) dan meneruskannya ke prompt.
  2. `_SCHEMA` diperluas dengan `assistant_reply` + `suggested_action`
     (keduanya OPSIONAL) sehingga Claude boleh menghasilkan balasan
     natural untuk pesan di luar vocabulary intent ERP.
  3. `_build_prompt()` menyertakan blok "RIWAYAT PERCAKAPAN" bila
     history tidak kosong.
  4. `ClaudeNLUResult` menyertakan `assistant_reply` + `suggested_action`.
  5. `_sanitize()` meneruskan field baru dari boundary validator.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass
from typing import Any

from src.ai.claude_client import ClaudeClient, ClaudeError
from src.ai.nlu.metrics import nlu_metrics
from src.ai.response_validator import (
    CLAUDE_INTENT_SCHEMA,
    RejectionReason,
    validate_claude_response_detailed,
    validate_safe_text,
)

logger = logging.getLogger(__name__)


# ============================================================
# Konstanta
# ============================================================
_MIN_CONFIDENCE = 0.45
_CACHE_TTL_SECONDS = 3600
_HISTORY_PROMPT_MAX_CHARS = 2400
_ASSISTANT_REPLY_MAX_CHARS = 600


# ============================================================
# Schema JSON yang dikirim ke Claude
# ============================================================
_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "intent":     {"type": "string", "enum": list(CLAUDE_INTENT_SCHEMA)},
        "entity":     {"type": ["string", "null"]},
        "date":       {"type": ["string", "null"]},
        "date_preset":{"type": ["string", "null"]},
        "sheet":      {"type": ["string", "null"]},
        "product":    {"type": ["string", "null"]},
        "vehicle":    {"type": ["string", "null"]},
        "shift":      {"type": ["string", "null"]},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "reason":     {"type": "string"},
        "assistant_reply": {"type": ["string", "null"]},
        "suggested_action": {"type": ["string", "null"]},
    },
    "required": ["intent", "confidence", "reason"],
}


# ============================================================
# Result dataclass
# ============================================================
@dataclass(frozen=True)
class ClaudeNLUResult:
    intent: str
    entity: str | None
    date: str | None
    date_preset: str | None
    sheet: str | None
    product: str | None
    vehicle: str | None
    shift: str | None
    confidence: float
    reason: str
    cached: bool = False
    # [FIX-PASSIVE-CLAUDE]
    assistant_reply: str | None = None
    suggested_action: str | None = None


# ============================================================
# ClaudeNLU
# ============================================================
class ClaudeNLU:
    """Claude NLU + assistant dengan schema ketat + cache Redis best-effort."""

    _cache_warned: bool = False

    def __init__(
        self,
        *,
        client: ClaudeClient | None = None,
        known_sheets: list[str] | None = None,
        known_products: list[str] | None = None,
        enabled: bool | None = None,
        assistant_enabled: bool | None = None,
        context_injector=None,
    ):
        self._client = client
        self._known_sheets = list(known_sheets or [])
        self._known_products = list(known_products or [])
        self._enabled = True if enabled is None else bool(enabled)
        if assistant_enabled is None:
            try:
                from src.config.settings import settings
                assistant_enabled = bool(
                    getattr(settings, "claude_assistant_enabled", True)
                )
            except Exception:  # noqa: BLE001
                assistant_enabled = True
        self._assistant_enabled = bool(assistant_enabled)
        self._client_error: str | None = None
        if self._client is None and self._enabled:
            try:
                self._client = ClaudeClient()
            except ClaudeError as exc:
                self._client_error = str(exc)
                self._enabled = False
                logger.info("Claude NLU nonaktif: %s", exc)
        if context_injector is None and self._enabled:
            try:
                from src.ai.context_injector import ContextInjector
                context_injector = ContextInjector()
            except Exception as exc: 
                logger.info("ContextInjector tidak aktif: %s", exc)
                context_injector = None
        self._injector = context_injector

    def available(self) -> bool:
        return self._enabled and self._client is not None

    @property
    def client_error(self) -> str | None:
        return self._client_error

    @property
    def is_configured(self) -> bool:
        return self._client_error is None

    @property
    def assistant_enabled(self) -> bool:
        return self._assistant_enabled

    def update_catalog(
        self,
        *,
        known_sheets: list[str] | None = None,
        known_products: list[str] | None = None,
    ) -> None:
        if known_sheets is not None:
            self._known_sheets = [str(s) for s in known_sheets if str(s).strip()]
        if known_products is not None:
            self._known_products = [str(p) for p in known_products if str(p).strip()]

    @classmethod
    def _log_cache_error(cls, exc: Exception) -> None:
        if not cls._cache_warned:
            cls._cache_warned = True
            logger.warning(
                "Cache Redis NLU gagal (dilaporkan sekali): %s", exc,
            )

    # ---------------- Sync ----------------
    def resolve(
        self,
        text: str,
        *,
        context: dict[str, Any] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> ClaudeNLUResult | None:
        if not self.available():
            return None

        # [FIX-PASSIVE-CLAUDE] Cache key diperluas dengan history fingerprint.
        cache_key = self._cache_key(text, context or {}, history or [])
        cached = self._cache_get(cache_key)
        if cached is not None:
            nlu_metrics.record_claude_call(latency_ms=None, cache_hit=True)
            return ClaudeNLUResult(**{**cached, "cached": True})

        started = time.perf_counter()
        try:
            raw = self._client.generate_text(
                self._build_prompt(text, context or {}, history or [])
            )
            payload = self._parse_json(raw)
            normalized = self._sanitize(payload)
            latency_ms = (time.perf_counter() - started) * 1000.0
            nlu_metrics.record_claude_call(latency_ms=latency_ms, cache_hit=False)
            if normalized is None:
                return None
            self._cache_set(cache_key, normalized)
            return ClaudeNLUResult(**{**normalized, "cached": False})
        except (ClaudeError, ValueError, TypeError) as exc:
            logger.warning("Claude NLU gagal: %s", exc)
            nlu_metrics.record_claude_call(
                latency_ms=(time.perf_counter() - started) * 1000.0,
                cache_hit=False,
            )
            return None

    async def resolve_async(
        self,
        text: str,
        *,
        context: dict[str, Any] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> ClaudeNLUResult | None:
        if not self.available():
            return None

        cache_key = self._cache_key(text, context or {}, history or [])
        cached = await self._cache_get_async(cache_key)
        if cached is not None:
            nlu_metrics.record_claude_call(latency_ms=None, cache_hit=True)
            return ClaudeNLUResult(**{**cached, "cached": True})

        started = time.perf_counter()
        try:
            prompt = self._build_prompt(text, context or {}, history or [])
            raw = await asyncio.to_thread(self._client.generate_text, prompt)
            payload = self._parse_json(raw)
            normalized = self._sanitize(payload)
            latency_ms = (time.perf_counter() - started) * 1000.0
            nlu_metrics.record_claude_call(latency_ms=latency_ms, cache_hit=False)
            if normalized is None:
                return None
            await self._cache_set_async(cache_key, normalized)
            return ClaudeNLUResult(**{**normalized, "cached": False})
        except (ClaudeError, ValueError, TypeError) as exc:
            logger.warning("Claude NLU gagal: %s", exc)
            nlu_metrics.record_claude_call(
                latency_ms=(time.perf_counter() - started) * 1000.0,
                cache_hit=False,
            )
            return None
    
    def resolve_with_tools(
        self,
        text: str,
        *,
        context: dict[str, Any] | None = None,
        history: list[dict[str, str]] | None = None,
        max_tool_rounds: int = 2,
    ) -> ClaudeNLUResult | None:
        if not self.available():
            return None
        if max_tool_rounds < 1:
            max_tool_rounds = 1
        try:
            from src.ai.tools import TOOL_DEFINITIONS, ToolExecutor
        except Exception as exc:  # noqa: BLE001
            logger.warning("tools import gagal: %s", exc)
            return None

        user_id = str((context or {}).get("user_id") or "").strip()
        executor = ToolExecutor(user_id=user_id) if user_id else None

        prompt = self._build_prompt(text, context or {}, history or [])
        rounds = 0
        text_reply: str | None = None
        try:
            while rounds < max_tool_rounds:
                rounds += 1
                payload = self._client.generate_with_tools(
                    prompt,
                    TOOL_DEFINITIONS,
                )
                if payload.get("text"):
                    text_reply = payload["text"]
                tool_uses = payload.get("tool_uses") or []
                if not tool_uses or executor is None:
                    break
                # Eksekusi tool lalu sambungkan ke prompt berikutnya.
                result_blocks: list[str] = []
                for tu in tool_uses:
                    name = str(tu.get("name") or "")
                    try:
                        outcome = executor.execute(name, tu.get("input") or {})
                    except Exception as exc:  # noqa: BLE001
                        outcome = {"ok": False, "error": str(exc)}
                    result_blocks.append(
                        f"TOOL_RESULT name={name} "
                        f"id={tu.get('id','')} "
                        f"result={outcome}"
                    )
                prompt = (
                    f"Hasil pemanggilan tools:\n"
                    + "\n".join(result_blocks)
                    + "\n\nBerikan jawaban akhir sebagai object JSON "
                      "sesuai SCHEMA (intent NONE jika tidak ada yang cocok)."
                )
        except (ClaudeError, ValueError, TypeError) as exc:
            logger.warning("resolve_with_tools gagal: %s", exc)
            return None

        if not text_reply:
            return None
        try:
            payload = self._parse_json(text_reply)
        except ValueError:
            return None
        normalized = self._sanitize(payload)
        if normalized is None:
            return None
        return ClaudeNLUResult(**{**normalized, "cached": False})

    # ---------------- Prompt & sanitize ----------------
    def _build_prompt(
        self,
        text: str,
        context: dict[str, Any],
        history: list[dict[str, str]],
    ) -> str:
        # ----- 1. Sheet hint (existing, tidak berubah) -----
        sheet_hint = ""
        if self._known_sheets:
            sample = ", ".join(self._known_sheets[:40])
            sheet_hint = (
                "\nDaftar sheet agen yang SAH — JANGAN mengarang di luar daftar: "
                f"{sample}"
            )

        # ----- 2. Product hint (existing, tidak berubah) -----
        product_hint = ""
        if self._known_products:
            sample = ", ".join(self._known_products[:20])
            product_hint = f"\nDaftar produk SAH: {sample}"

        # ----- 3. Schema JSON (existing, tidak berubah) -----
        schema_text = json.dumps(_SCHEMA, ensure_ascii=False, indent=2)

        # ----- 4. Context non-otoritatif (existing, tidak berubah) -----
        context_text = json.dumps(
            context or {}, ensure_ascii=False, default=str
        )[:800]

        # ----- 5. History block (existing, tidak berubah) -----
        history_block = ""
        if history:
            lines: list[str] = []
            budget = _HISTORY_PROMPT_MAX_CHARS
            try:
                from src.config.settings import settings
                _max_turns = int(getattr(settings, "claude_max_history_turns", 20))
            except Exception:  # noqa: BLE001
                _max_turns = 20
            for turn in history[-(_max_turns * 2):]:
                role = str(turn.get("role") or "user").strip().lower()
                label = "User" if role != "assistant" else "Anda"
                body = " ".join(str(turn.get("text") or "").split())
                if not body:
                    continue
                line = f"- {label}: {body}"
                if len(line) > budget:
                    break
                lines.append(line)
                budget -= len(line)
            if lines:
                history_block = (
                    "\n\nRIWAYAT PERCAKAPAN (paling lama → terbaru):\n"
                    + "\n".join(lines)
                )

        # ----- 6. Assistant hint (existing, tidak berubah) -----
        assistant_hint = ""
        if self._assistant_enabled:
            assistant_hint = (
                "\n\nMODE ASSISTANT AKTIF:\n"
                "- Bila pesan user BUKAN perintah ERP yang dikenal, isi field "
                "`assistant_reply` dengan balasan natural, ramah, dan solutif "
                "(maks 400 karakter). Sertakan saran tindakan konkret.\n"
                "- Bila user ambigu, isi `assistant_reply` dengan pertanyaan "
                "klarifikasi singkat (1 kalimat) + 2 opsi jawaban.\n"
                "- Bila user meminta bantuan fitur, isi `suggested_action` "
                "dengan salah satu: menu, help, laporan, input, kelola, hapus.\n"
                "- JANGAN mengarang data (angka, nama agen, invoice, dll.)."
            )

        # ============================================================
        # [A.1] DYNAMIC CONTEXT INJECTION — PATCH BARU
        #
        # Menyuntikkan (fail-soft) ke prompt:
        #   - user_id + roles + permissions (dari `authorization`)
        #   - katalog agen (dari `InvoiceService.list_sheets()`)
        #   - katalog produk (dari `ProductRepository.active()`)
        #   - RAG snippet frasa historis (dari `security.lexicon` via
        #     `pg_trgm.similarity()` — index GIN `idx_lexicon_phrase_trgm`
        #     sudah terpasang di `005_indexes.sql`)
        #   - history percakapan (di-delegasikan agar konsisten)
        #
        # Kegagalan pada langkah ini TIDAK menghentikan NLU — hanya
        # `logger.warning` + `context_block = ""`, sehingga prompt tetap
        # valid dan kontrak `_build_prompt()` tidak berubah.
        # ============================================================
        context_block = ""
        if getattr(self, "_injector", None) is not None:
            try:
                injected = self._injector.build(
                    user_id=str(
                        (context or {}).get("user_id") or ""
                    ).strip() or None,
                    text=text,
                    history=history or [],
                )
                context_block = injected.to_prompt_block()
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "ContextInjector.build gagal di _build_prompt: %s", exc,
                )
                context_block = ""

        dynamic_block = (
            f"\n\nKONTEKS DINAMIS (otomatis):\n{context_block}\n"
            if context_block else ""
        )

        # ----- 7. Prompt final (existing + dynamic_block) -----
        return (
            "Anda adalah asisten cerdas SISTADIM ERP — bukan hanya classifier.\n"
            "Tugas: memahami pesan user, mengembalikan JSON sesuai schema, dan "
            "(opsional) memberi balasan natural untuk pesan di luar intent ERP.\n"
            "Anda TIDAK BOLEH mengeksekusi transaksi, memanggil Google Sheets, "
            "atau mengarang nama agen/produk/nomor.\n"
            "Jika ragu, gunakan intent NONE dan confidence rendah, lalu isi "
            "`assistant_reply` dengan pertanyaan klarifikasi.\n"
            f"{dynamic_block}\n"
            f"SCHEMA:\n{schema_text}\n"
            f"{sheet_hint}{product_hint}\n"
            f"KONTEKS (non-otoritatif):\n{context_text}"
            f"{history_block}"
            f"{assistant_hint}\n\n"
            f"PESAN USER:\n{text}\n\n"
            "Balas HANYA object JSON sesuai SCHEMA, tanpa teks lain."
        )

    @staticmethod
    def _parse_json(raw: str) -> dict[str, Any]:
        s = str(raw or "").strip()
        if s.startswith("```"):
            s = s.strip("`")
            if s.lower().startswith("json"):
                s = s[4:]
            s = s.strip()
        try:
            payload = json.loads(s)
        except json.JSONDecodeError as exc:
            raise ValueError("Output Claude bukan JSON valid.") from exc
        if not isinstance(payload, dict):
            raise ValueError("Output Claude harus object JSON.")
        return payload

    def _sanitize(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Sanitasi payload Claude via boundary layer.

        [FIX-ASSISTANT-BYPASS] Bila payload murni-assistant (intent NONE
        atau kosong) dan memuat `assistant_reply`, terima langsung tanpa
        melewati validator intent. Alasan: `validate_claude_response_detailed`
        menolak payload dengan intent NONE (`UNKNOWN_NONE_INTENT`) SEBELUM
        melihat `assistant_reply`, sehingga jalur assistant tidak pernah
        ter-trigger. Bypass hanya aktif bila `claude_assistant_enabled`.

        Field `confidence` untuk jalur bypass tetap dibaca dari payload
        dan di-clamp ke [0, 1] — gate threshold assistant dilakukan di
        pipeline (`claude_assistant_min_confidence`).
        """
        # ---------------- Bypass: payload murni assistant ----------------
        if self._assistant_enabled:
            raw_intent = str(payload.get("intent") or "").strip().upper()
            assistant_text = validate_safe_text(
                payload.get("assistant_reply"),
                max_len=_ASSISTANT_REPLY_MAX_CHARS,
            )
            if assistant_text and raw_intent in {"NONE", "UNKNOWN", ""}:
                try:
                    confidence = float(payload.get("confidence") or 0.0)
                except (TypeError, ValueError):
                    confidence = 0.0
                confidence = max(0.0, min(1.0, confidence))
                return {
                    "intent": "unknown",
                    "entity": None,
                    "date": None,
                    "date_preset": None,
                    "sheet": None,
                    "product": None,
                    "vehicle": None,
                    "shift": None,
                    "confidence": confidence,
                    "reason": (
                        validate_safe_text(payload.get("reason"), max_len=240)
                        or ""
                    ),
                    "assistant_reply": assistant_text,
                    "suggested_action": validate_safe_text(
                        payload.get("suggested_action"), max_len=60,
                    ),
                }

        # ---------------- Jalur normal (tidak berubah) ----------------
        result, reason = validate_claude_response_detailed(
            payload,
            known_sheets=self._known_sheets,
            known_products=self._known_products,
            min_confidence=_MIN_CONFIDENCE,
        )
        if result is None:
            if (
                reason == RejectionReason.UNKNOWN_INTENT
                and self._assistant_enabled
            ):
                assistant_text = validate_safe_text(
                    payload.get("assistant_reply"),
                    max_len=_ASSISTANT_REPLY_MAX_CHARS,
                )
                if assistant_text:
                    try:
                        confidence = float(
                            payload.get("confidence") or 0.0
                        )
                    except (TypeError, ValueError):
                        confidence = 0.0
                    confidence = max(0.0, min(1.0, confidence))
                    return {
                        "intent": "custom",
                        "entity": None, "date": None, "date_preset": None,
                        "sheet": None, "product": None,
                        "vehicle": None, "shift": None,
                        "confidence": confidence,
                        "reason": validate_safe_text(
                            payload.get("reason"), max_len=240,
                        ) or "",
                        "assistant_reply": assistant_text,
                        "suggested_action": validate_safe_text(
                            payload.get("suggested_action"), max_len=60,
                        ),
                    }
            if reason != RejectionReason.NONE:
                logger.debug("Claude NLU payload ditolak: %s", reason)
            return None
        
        if not self._assistant_enabled:
            result["assistant_reply"] = None
            result["suggested_action"] = None
        return result

    # ---------------- Cache ----------------
    @staticmethod
    def _cache_key(
        text: str,
        context: dict[str, Any],
        history: list[dict[str, str]],
    ) -> str:
        history_digest = hashlib.sha256(
            json.dumps(history or [], sort_keys=True, default=str).encode()
        ).hexdigest()[:12]
        raw = json.dumps(
            {
                "t": " ".join(str(text).split()),
                "c": context,
                "h": history_digest,
            },
            ensure_ascii=False, sort_keys=True, default=str,
        ).encode()
        digest = hashlib.sha256(raw).hexdigest()[:24]
        return f"nlu:claude:{digest}"

    @classmethod
    def _cache_get(cls, key: str) -> dict[str, Any] | None:
        try:
            from src.cache import get_cache_client
            client = get_cache_client()
            if not client.enabled():
                return None
            value = client.get_sync(key)
            if isinstance(value, dict):
                return value
        except Exception as exc:
            cls._log_cache_error(exc)
            return None
        return None

    @classmethod
    def _cache_set(cls, key: str, value: dict[str, Any]) -> None:
        try:
            from src.cache import get_cache_client
            client = get_cache_client()
            if not client.enabled():
                return
            client.set_sync(key, value, _CACHE_TTL_SECONDS)
        except Exception as exc:
            cls._log_cache_error(exc)

    @classmethod
    async def _cache_get_async(cls, key: str) -> dict[str, Any] | None:
        try:
            from src.cache import get_cache_client
            client = get_cache_client()
            if not client.enabled():
                return None
            value = await client.get(key)
            if isinstance(value, dict):
                return value
        except Exception as exc:
            cls._log_cache_error(exc)
            return None
        return None

    @classmethod
    async def _cache_set_async(cls, key: str, value: dict[str, Any]) -> None:
        try:
            from src.cache import get_cache_client
            client = get_cache_client()
            if not client.enabled():
                return
            await client.set(key, value, _CACHE_TTL_SECONDS)
        except Exception as exc:
            cls._log_cache_error(exc)


__all__ = ["ClaudeNLU", "ClaudeNLUResult"]