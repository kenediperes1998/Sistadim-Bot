"""Tool definitions untuk Anthropic tool_use (A.1, A.4, A.8).

Setiap tool dipetakan ke handler deterministik di
`src/ai/tool_executor.py` (A.5).

Kontrak keamanan (A.9):
    - `TOOL_DEFINITIONS` = satu-satunya daftar tool yang dikirim ke Claude.
    - Handler dieksekusi hanya jika nama tool ada di whitelist
      `tool_executor._TOOL_HANDLERS`.
    - Tidak ada import dinamis dari nama tool.

`ToolExecutor` lama dipertahankan untuk backward-compat
(`ClaudeNLU.resolve_with_tools`) — hanya `list_intents` + `dispatch_intent`.
Implementasi baru ada di `tool_executor.py`.
"""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)


_FILTERS_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "description": (
        "Filter opsional: "
        "nama_customer, agen, customer, sheet, sub_agent, "
        "produk, nama_produk, mobil, nomor_mobil, "
        "supir, driver, shift, status, batch_index, warna, sales, "
        "min_outstanding, max_outstanding, "
        "min_pembayaran, max_pembayaran, "
        "min_total_invoice, max_total_invoice, "
        "min_saldo, max_saldo, "
        "hanya_belum_lunas, hanya_tanpa_pembayaran, has_payment, "
        "has_note, tanpa_jatuh_tempo, partially_paid, "
        "date_preset, start_date, end_date, "
        "page, page_size, sort_by, sort_dir, q. "
        "Nilai numerik pakai angka (mis. 5000000 untuk '5 juta'). "
        "date_preset menerima: today, yesterday, this_week, last_week, "
        "this_month, last_month, this_year, last_year."
    ),
}

_REPORT_PARAMS = {
    "type": "object",
    "properties": {
        "parameter": {
            "type": ["string", "null"],
            "description": (
                "Wajib untuk parameter_type='date' (DD-MM-YYYY), "
                "'month' (MM-YYYY), 'year' (YYYY), "
                "'range' (DD-DD atau DD-DD|MM-YYYY), "
                "'last_days' (N), 'latest' (N), 'name' (nama agen/customer). "
                "Kosongkan (null) untuk preset (this_month, today, dll.)."
            ),
        },
        "parameter_type": {
            "type": ["string", "null"],
            "enum": [
                None,
                "today", "yesterday",
                "this_week", "last_week",
                "this_month", "last_month",
                "this_year", "last_year",
                "date", "month", "year",
                "last_days", "range", "latest", "name",
                "due_today", "due_date", "due_soon", "due_day",
            ],
            "description": (
                "Preset (parameter=null): today, yesterday, "
                "this_week, last_week, this_month, last_month, "
                "this_year, last_year. "
                "Butuh parameter: date=DD-MM-YYYY, month=MM-YYYY, "
                "year=YYYY, range=DD-DD|MM-YYYY, last_days=N, latest=N, "
                "name=nama agen/customer."
            ),
        },
        "filters": _FILTERS_SCHEMA,
    },
}


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    # ---------- Navigasi ----------
    {"name": "menu", "description": "Tampilkan menu utama ChatBot-MPA.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "help", "description": "Tampilkan bantuan perintah.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "logout", "description": "Logout user dari sesi WhatsApp.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "whoami", "description": "Identitas user (user_id, role, permission).",
     "input_schema": {"type": "object", "properties": {}}},

    # ---------- Laporan (read-only) ----------
    {"name": "laporan_penjualan",
     "description": "Laporan penjualan (default: hari ini).",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_invoice",
     "description": (
        "Laporan invoice generik: 'laporan invoice', 'laporan faktur', "
        "'daftar invoice', 'invoice semua'. Menampilkan outstanding "
        "(belum lunas) yang belum jatuh tempo maupun sudah. "
        "JANGAN dipakai untuk 'invoice jatuh tempo' → pakai "
        "invoice_jatuh_tempo. Untuk 'outstanding/compact' → "
        "pakai invoice_outstanding."
     ),
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_pengiriman",
     "description": "Laporan pengiriman dari operasional C.",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_produksi",
     "description": "Laporan produksi dari operasional C.",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_piutang",
     "description": "Laporan piutang (outstanding) per agen.",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_komisi",
     "description": "Laporan komisi agen.",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_pembayaran",
     "description": "Laporan pembayaran masuk.",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_riject",
     "description": "Laporan reject/retur.",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_cctv",
     "description": "Laporan validasi CCTV.",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_penagihan",
     "description": "Laporan penagihan (piutang domain).",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_keterangan_agen",
     "description": "Laporan keterangan agen (status + tunggakan).",
     "input_schema": _REPORT_PARAMS},
    {"name": "laporan_audit",
     "description": "Laporan audit log terbaru.",
     "input_schema": _REPORT_PARAMS},

    # ---------- Invoice ----------
    {"name": "invoice_jatuh_tempo",
     "description": (
        "Invoice berdasarkan jatuh tempo. mode wajib: "
        "due_soon (mendekati jatuh tempo), "
        "overdue (sudah lewat), "
        "due_today (jatuh tempo hari ini)."
     ),
     "input_schema": {
        "type": "object",
        "properties": {
            "mode": {"type": "string",
                     "enum": ["due_soon", "overdue", "due_today"]},
            "parameter": {"type": ["string", "null"]},
            "parameter_type": {
                "type": ["string", "null"],
                "enum": [None, "today", "yesterday", "date",
                         "month", "year", "last_days", "range"],
            },
            "filters": _FILTERS_SCHEMA,
        },
        "required": ["mode"],
     }},
    {"name": "invoice_outstanding",
     "description": "Invoice belum lunas (outstanding), format compact.",
     "input_schema": _REPORT_PARAMS},
    {"name": "invoice_find",
     "description": "Cari invoice berdasarkan nomor (contoh: 'kamal 037' atau 'INV/KAMAL/037').",
     "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "minLength": 1, "maxLength": 100},
        },
        "required": ["query"],
     }},
    {"name": "list_belum_pembayaran",
     "description": "Daftar invoice belum pembayaran (unpaid list).",
     "input_schema": _REPORT_PARAMS},

    # ---------- Input / workflow ----------
    {"name": "input_produksi",
     "description": "Mulai wizard input produksi (10 langkah).",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "input_penjualan",
     "description": "Mulai wizard input penjualan (7 langkah).",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "input_pengiriman",
     "description": "Mulai wizard input pengiriman (6 langkah).",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "input_pembayaran",
     "description": (
        "Mulai wizard input pembayaran. Format one-shot "
        "'pembayaran masuk agen X <tanggal> sebesar Y' ditangani "
        "otomatis oleh wizard."
     ),
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "input_komisi",
     "description": "Mulai wizard pencairan komisi (2 langkah).",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "input_invoice",
     "description": (
        "Mulai wizard pembuatan invoice virtual batching (3 langkah): "
        "Agen → Tanggal Mulai → Tanggal Selesai."
     ),
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "input_riject",
     "description": "Mulai wizard input reject.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "validasi_cctv",
     "description": "Mulai wizard validasi admin CCTV (2 langkah).",
     "input_schema": {"type": "object", "properties": {}}},
]


# ============================================================
# DEPRECATED — dipakai hanya oleh `ClaudeNLU.resolve_with_tools`
# ============================================================
class ToolExecutor:
    """DEPRECATED. Untuk eksekusi tool baru gunakan
    `src.ai.tool_executor.ToolExecutor` (membutuhkan handler context).
    """

    def __init__(self, *, user_id: str, registry=None, authorization=None):
        self._user_id = str(user_id or "").strip()
        if registry is not None:
            self._registry = registry
        else:
            from src.services.intent_registry import get_registry
            self._registry = get_registry()
        if authorization is not None:
            self._authz = authorization
        else:
            try:
                from src.auth.runtime import authorization as a
                self._authz = a
            except Exception:
                self._authz = None

    def allowed_tools(self) -> list[str]:
        return ["list_intents", "dispatch_intent"]

    def execute(self, name: str, tool_input: dict | None) -> dict[str, Any]:
        if name == "list_intents":
            return self._list_intents()
        if name == "dispatch_intent":
            return self._dispatch_intent(dict(tool_input or {}))
        return {"ok": False,
                "error": f"tool tidak dikenal (deprecated): {name}"}

    def _list_intents(self) -> dict[str, Any]:
        try:
            intents = self._registry.all_intents() or []
            return {"ok": True, "intents": [
                {"intent_key": i.intent_key,
                 "command": i.command,
                 "claude_schema": i.claude_schema} for i in intents]},
        except Exception as exc:
            return {"ok": False, "error": f"list_intents gagal: {exc}"}

    def _dispatch_intent(self, tool_input: dict[str, Any]) -> dict[str, Any]:
        intent_key = str(tool_input.get("intent_key") or "").strip()
        if not intent_key:
            return {"ok": False, "error": "intent_key wajib diisi"}
        spec = self._registry.get_command(intent_key)
        if spec is None:
            return {"ok": False,
                    "error": f"intent_key tidak terdaftar: {intent_key}"}
        if spec.permission_code and self._authz is not None:
            try:
                self._authz.check(self._user_id, spec.permission_code)
            except PermissionError as exc:
                return {"ok": False, "error": f"permission: {exc}"}
        try:
            result = spec.invoke(
                raw_text="",
                parameter=tool_input.get("parameter"),
                parameter_type=tool_input.get("parameter_type"),
                filters=dict(tool_input.get("filters") or {}),
            )
        except Exception as exc:
            log.exception("dispatch_intent %s gagal", intent_key)
            return {"ok": False, "error": f"invoke gagal: {exc}"}
        if result is None:
            return {"ok": False, "error": "handler tidak mengembalikan hasil"}
        return {"ok": True, "intent_key": intent_key, "result": result}


__all__ = ["TOOL_DEFINITIONS", "ToolExecutor"]