# /home/nitesane98/Documents/Sistadim-ERP/src/ai/intent_parser.py
""" Claude sebagai otak utama + konsumsi boundary.

    - `qf.find_parameter()`   menggantikan `_extract_period()`
    - `qf.find_filters()`     menggantikan `_extract_filters()`
    - `qf.to_number()`        menggantikan `_to_number()`

Kontrak publik `IntentParser.parse()` tidak berubah; perubahan additive.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from src.ai.claude_client import ClaudeClient, ClaudeError
from src.ai.response_validator import (
    ALLOWED_INTENTS,
    AIResponseValidationError,
    KNOWN_FILTER_KEYS,
    sanitize_filters,
    validate_ai_result,
)
from src.services import query_filter as qf

logger = logging.getLogger(__name__)


def _resolve_primary_flag() -> bool:
    try:
        from src.config.settings import settings
        return bool(getattr(settings, "claude_primary_nlu_enabled", True))
    except Exception:  # noqa: BLE001
        env = os.getenv("CLAUDE_PRIMARY_NLU_ENABLED", "true").strip().lower()
        return env in {"1", "true", "yes", "ya", "y"}


# ============================================================================
# Deterministic detection — FALLBACK
# ============================================================================
def _detect_intent_deterministic(text: str) -> dict[str, Any]:
    low = " ".join(str(text or "").lower().split())
    result: dict[str, Any] = {
        "intent": "unknown",
        "parameter": None,
        "parameter_type": None,
        "filters": {},
    }

    if re.fullmatch(
        r"(hi|hai|halo|hello|hallo|hei|pagi|siang|sore|malam|"
        r"selamat\s+(pagi|siang|sore|malam))[!.,\s]*",
        low,
    ):
        result["intent"] = "greeting"
        return result

    if re.search(r"\b(menu|menu utama|tampilkan menu|buka menu|kembali ke menu)\b", low):
        result["intent"] = "menu"
        return result

    if re.fullmatch(r"(logout|keluar|log out)", low.strip()):
        result["intent"] = "logout"
        return result

    if re.search(r"\b(help|bantuan|cara menggunakan|filter (data )?apa|"
                 r"apa saja.{0,20}filter|filter.{0,20}apa saja)\b", low):
        result["intent"] = "help"
        return result

    if (
        re.search(r"\b(siapa|role|peran|jabatan|permission|hak\s+akses|identitas)\b", low)
        and re.search(r"\b(saya|aku|gue|gw)\b", low)
        and not re.search(r"\b(laporan|report|lapor|input|daftar|lihat|cari|tampilkan)\b", low)
    ):
        result["intent"] = "whoami"
        return result

    entity = None
    if re.search(r"\bproduksi\b", low):
        entity = "produksi"
    elif re.search(r"\bpengiriman\b|\bdelivery\b", low):
        entity = "pengiriman"
    elif re.search(r"\bpenjualan\b|\btransaksi\b", low):
        entity = "penjualan"
    elif re.search(r"\bpiutang\b|\bpenerimaan\b", low):
        entity = "piutang"
    elif re.search(r"\binvoice\b|\bfaktur\b|\btagihan\b|\btenggang\b", low):
        entity = "invoice"
    elif re.search(r"\bpembayaran\b|\bbayaran\b|\bdibayar\b", low):
        entity = "pembayaran"
    elif re.search(r"\bkomisi\b", low):
        entity = "komisi"

    is_report = bool(re.search(r"\b(laporan|report|lapor)\b", low))
    is_query = bool(re.search(
        r"\b(lihat|lihatkan|tampilkan|tunjukkan|buka|cek|cari|"
        r"data|informasi|daftar|list)\b", low
    ))
    is_time = bool(re.search(
        r"\b(hari ini|today|kemarin|kemaren|yesterday|sekarang|saat ini)\b", low
    ))

    if entity and (is_report or is_query or is_time):
        if entity == "invoice" and re.search(r"\b(jatuh\s+tempo|tempo|tenggang)\b", low):
            result["intent"] = "invoice_jatuh_tempo"
        else:
            result["intent"] = f"laporan_{entity}"

        # [FIX-CENTRAL-QUERY-FILTER] Delegate ke query_filter.
        parameter, parameter_type = qf.find_parameter(low)
        result["parameter_type"] = parameter_type
        result["parameter"] = parameter

    # [FIX-CENTRAL-QUERY-FILTER] Delegate ke query_filter.
    result["filters"] = qf.find_filters(low)
    return result


# ============================================================================
# IntentParser — [FIX-CLAUDE-PRIMARY] Claude dijalankan lebih dulu
# ============================================================================
class IntentParser:
    def __init__(self, client: ClaudeClient | None = None):
        self.client = client

    def _get_client(self) -> ClaudeClient:
        if self.client is None:
            self.client = ClaudeClient()
        return self.client

    def parse(self, text: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        normalized = " ".join(str(text or "").strip().split())
        if not normalized:
            return self._empty_result()

        primary = _resolve_primary_flag()
        ai_result: dict[str, Any] = {}
        det: dict[str, Any] = {"intent": "unknown", "parameter": None,
                                "parameter_type": None, "filters": {}}

        if primary:
            ai_result = self._call_claude(normalized, context or {})
            ai_intent = str(ai_result.get("intent") or "").strip().lower()
            ai_unknown = not ai_intent or ai_intent in {"unknown", "clarification"}
            if ai_unknown:
                det = _detect_intent_deterministic(normalized)
        else:
            det = _detect_intent_deterministic(normalized)
            det_intent = str(det.get("intent") or "").strip().lower()
            if det_intent in {"unknown", "clarification", ""}:
                ai_result = self._call_claude(normalized, context or {})

        ai_intent = str(ai_result.get("intent") or "").strip().lower()
        ai_unknown = not ai_intent or ai_intent in {"unknown", "clarification"}
        det_intent = str(det.get("intent") or "").strip().lower()
        det_unknown = det_intent in {"unknown", "clarification", ""}

        if not ai_unknown:
            final_intent = ai_result.get("intent")
            final_ptype = ai_result.get("parameter_type") or det.get("parameter_type")
            final_param = ai_result.get("parameter") or det.get("parameter")
        elif not det_unknown:
            final_intent = det["intent"]
            final_ptype = det.get("parameter_type")
            final_param = det.get("parameter")
        else:
            final_intent = "unknown"
            final_ptype = None
            final_param = None

        det_filters = sanitize_filters(det.get("filters")) or {}
        ai_filters = sanitize_filters(ai_result.get("filters")) or {}
        merged_filters: dict[str, Any] = {}
        if det_filters:
            merged_filters.update(det_filters)
        if ai_filters:
            merged_filters.update(ai_filters)

        return {
            "intent": final_intent,
            "parameter": final_param,
            "parameter_type": final_ptype,
            "confidence": float(ai_result.get("confidence") or (
                0.95 if not ai_unknown else
                (0.85 if not det_unknown else 0.3)
            )),
            "filters": merged_filters or None,
        }

    def _call_claude(self, normalized: str, context: dict[str, Any]) -> dict[str, Any]:
        try:
            raw = self._get_client().generate_json(
                self._build_prompt(normalized, context)
            )
            ai_result = validate_ai_result(raw) or {}
            if not isinstance(ai_result, dict):
                ai_result = {}
            return ai_result
        except (ClaudeError, AIResponseValidationError) as exc:
            logger.warning("IntentParser: Claude gagal, akan fallback: %s", exc)
            return {}
        except Exception as exc:  # noqa: BLE001
            logger.exception("IntentParser: Claude unexpected error: %s", exc)
            return {}

    @staticmethod
    def _empty_result() -> dict[str, Any]:
        return {
            "intent": "unknown",
            "parameter": None,
            "parameter_type": None,
            "filters": None,
        }

    @staticmethod
    def _build_prompt(text: str, context: dict[str, Any]) -> str:
        intent_lines = "\n".join(
            f"  - {key}" for key in sorted(ALLOWED_INTENTS.keys())
        )
        filter_lines = ", ".join(sorted(KNOWN_FILTER_KEYS))
        context_text = json.dumps(
            context or {}, ensure_ascii=False, default=str
        )[:800]

        return (
            "Anda adalah otak NLU utama ChatBot-MPA. Jangan menjalankan aksi bisnis.\n"
            "Tugas hanya memahami bahasa pengguna dan mengembalikan JSON.\n\n"
            "Intent yang DIIZINKAN (pilih salah satu; jangan mengarang):\n"
            f"{intent_lines}\n\n"
            "parameter_type yang DIIZINKAN:\n"
            "  null, today, yesterday, date, name, month, year, latest,\n"
            "  range, last_days, today_shift, yesterday_shift,\n"
            "  today_product, yesterday_product, due_day, due_today, due_date,\n"
            "  this_week, last_week, this_month, last_month, this_year, last_year.\n"
            "Tanggal WAJIB format DD-MM-YYYY "
            "(mis. '20 September 2026' → '20-09-2026').\n\n"
            "FILTERS — isi key 'filters' bila ada penyaring eksplisit. "
            "Key yang dikenal:\n"
            f"  {filter_lines}\n"
            "JANGAN masukkan kata 'hari ini'/'kemarin'/'bulan ini' ke filters — "
            "itu parameter_type.\n"
            "Bila ada penyaring di luar daftar, LETAKKAN APA ADANYA ke filters "
            "(forward-compatible) — JANGAN dibuang.\n\n"
            "CONTOH:\n"
            "  'laporan invoice jatuh tempo citra' → "
            '{"intent":"invoice_jatuh_tempo","filters":{"nama_customer":"citra"}}\n'
            "  'pengiriman mobil B9543UCO shift 1' → "
            '{"intent":"laporan_pengiriman",'
            '"filters":{"mobil":"B9543UCO","shift":"S1"}}\n'
            "  'komisi belum cair bulan ini' → "
            '{"intent":"laporan_komisi","parameter_type":"this_month",'
            '"filters":{"hanya_belum_lunas":true}}\n'
            "  'tolong buatkan invoice untuk CITRA' → "
            '{"intent":"input_invoice","filters":{"nama_customer":"CITRA"}}\n'
            "  'catat pembayaran 5jt untuk INV/KAMAL/037' → "
            '{"intent":"input_pembayaran","parameter":"5000000",'
            '"filters":{"invoice_id":"INV/KAMAL/037"}}\n'
            "  'siapa saya' → {\"intent\":\"whoami\"}\n\n"
            "Kembalikan HANYA JSON: intent, parameter, parameter_type, "
            "confidence, filters.\n\n"
            f"KONTEKS:\n{context_text}\n\n"
            f"PESAN:\n{text}"
        )


__all__ = ["IntentParser"]