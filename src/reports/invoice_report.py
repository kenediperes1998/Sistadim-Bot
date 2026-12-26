# /home/nitesane98/Documents/Sistadim-ERP/src/reports/invoice_report.py
"""Laporan Invoice — mengunakan `query_filter` kanonik.

[REFACTOR-QUERY-FILTER] `_select_sheets` mendelegasikan pemilihan sheet
multi-agen ke `query_filter.search_sheets`.

[07-LAPORAN-INVOICE] Method baru (semua memakai qf.filter_rows /
qf.sort_rows / qf.top_n_rows / qf.group_rows / qf.aggregate_rows):

    - summary()                  → S9 (ringkasan invoice)
    - due_summary()              → 04 S12 (ringkasan invoice jatuh tempo)
    - top_invoices(limit=10)     → R1
    - by_batch(batch_index=1)    → R4
    - overdue_only()             → R6
    - no_due_date()              → R7
    - with_note()                → R8
    - by_status(status)          → R9
    - outstanding_by_agent()     → R12
    - due_this_month()           → R13
    - paid_invoices()            → R14
    - unpaid_no_payment()        → R15
    - latest_invoices(limit=5)   → R19
    - compare_periods()          → R20

    Method TIDAK ditambahkan (per constraint "jangan berasumsi"):
    - by_color()      → tidak ada field `warna` di `_build_cycle_row`
    - with_discount() → tidak ada field `diskon`
    - by_sales()      → tidak ada field `sales`
    - orphan_invoices() → tidak dapat dideteksi handal
"""
from __future__ import annotations

import csv
import io
import logging
import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlparse

from src.services.invoice_service import InvoiceService
from src.services import query_filter as qf
from src.ui import (
    BANKNOTE, CAL, CLIP, CRYSTAL, ERR, INFO, INBOX, MAX_ITEMS, MONEY, PAGE,
    PEN, RECEIPT, SEPARATOR_LIGHT, USER, WARN_PRE,
    empty_state, field_line, format_date, format_idr, format_qty,
    more_items, parse_date, report_header,
)

MAX_DISPLAY = MAX_ITEMS
DEFAULT_LOOKAHEAD_DAYS = 30

EXPORT_PATH = "/invoice/xlsx"
CSV_EXPORT_PATH = "/invoice/csv"
_DEFAULT_EXPORT_DIR = Path("exports") / "invoice"

_STATUS_EMOJI = {
    "LUNAS":              "✅",
    "BELUM_LUNAS":        "⏳",
    "LANCAR":             "📈",
    "JATUH_TEMPO":        "⏰",
    "PERINGATAN_3_HARI":  "⚠️",
    "CASH_CPB":           "💳",
}

# ============================================================
# [INVOICE-COLOR] Peta warna invoice → perusahaan + rekening.
#   a. Hijau → DINGIN ES BERSAMA CV  (BANK BCA 287 2922777)
#   b. Pink  → MURNI ES KRISTAL CV   (BANK BCA 287 5339999)
#   c. Biru  → SEJUK ES PERKASA CV   (BANK BCA 287 3333880)
# ============================================================
INVOICE_COLOR_MAP: dict[str, dict[str, str]] = {
    "hijau": {
        "label": "Hijau",
        "company": "DINGIN ES BERSAMA CV",
        "bank_account": "287 2922777",
        "note": (
            "Note : Pembayaran Harap Transfer ke BANK BCA "
            "287 2922777 A/N DINGIN ES BERSAMA CV"
        ),
    },
    "pink": {
        "label": "Pink",
        "company": "MURNI ES KRISTAL CV",
        "bank_account": "287 5339999",
        "note": (
            "Note : Pembayaran Harap Transfer ke BANK BCA "
            "287 5339999 A/N MURNI ES KRISTAL CV"
        ),
    },
    "biru": {
        "label": "Biru",
        "company": "SEJUK ES PERKASA CV",
        "bank_account": "287 3333880",
        "note": (
            "Note : Pembayaran Harap Transfer ke BANK BCA "
            "287 3333880 A/N SEJUK ES PERKASA CV"
        ),
    },
}

_COLOR_FILL_HEX: dict[str, str] = {
    "hijau": "00B050",
    "pink":  "E0457B",
    "biru":  "0070C0",
}

_CHAT_INV_SLASH_RE = re.compile(
    r"\bINV/([A-Z0-9 _.-]+?)/(\d{1,4})\b",
    re.IGNORECASE,
)
_CHAT_SPECIFIC_INVOICE_RE = re.compile(
    r"\binvoice\s+([a-z][a-z0-9 _.-]{1,30}?)\s+(\d{1,4})\b",
    re.IGNORECASE,
)
_CHAT_REMINDER_RE = re.compile(
    r"\b(?:kirim\s+)?reminder\s+invoice\b"
    r"|\breminder\s+jatuh\s+tempo\b"
    r"|\bkirim\s+reminder\b",
    re.IGNORECASE,
)

_CHAT_DUE_SUMMARY_RE = re.compile(
    r"\b(?:ringkasan|summary|total)\s+invoice\s+jatuh\s+tempo\b", re.IGNORECASE,
)
_CHAT_SUMMARY_RE = re.compile(
    r"\b(?:ringkasan|summary)\s+invoice\b"
    r"|\b(?:total)\s+invoice\s+(?:semua|keseluruhan)\b",
    re.IGNORECASE,
)
_CHAT_COMPARE_RE = re.compile(
    r"\bbandingkan\s+invoice\b"
    r"|\binvoice\s+(?:bulan\s+ini|this\s+month)\s+vs\b",
    re.IGNORECASE,
)
_CHAT_BY_BATCH_RE = re.compile(
    r"\binvoice\s+batch\s+(\d{1,4})\b", re.IGNORECASE,
)
_CHAT_OUTSTANDING_AGENT_RE = re.compile(
    r"\binvoice\s+outstanding\s+(?:per\s+agen|per\s+agent)\b"
    r"|\boutstanding\s+per\s+agen\b"
    r"|\binvoice\s+per\s+agen\b",
    re.IGNORECASE,
)
_CHAT_DUE_MONTH_RE = re.compile(
    r"\binvoice\s+jatuh\s+tempo\s+bulan\s+ini\b", re.IGNORECASE,
)
_CHAT_DUE_WEEK_RE = re.compile(
    r"\binvoice\s+jatuh\s+tempo\s+(?:minggu\s+ini|7\s+hari)\b",
    re.IGNORECASE,
)
_CHAT_DUE_DETAIL_RE = re.compile(
    r"\b(?:detail|rinci|rincian)\s+invoice\s+jatuh\s+tempo\b"
    r"|\binvoice\s+jatuh\s+tempo\s+(?:detail|rinci|rincian)\b",
    re.IGNORECASE,
)
_CHAT_TOP_RE = re.compile(
    r"\b(?:top\s+(\d{1,3})\s+invoice"
    r"|invoice\s+terbesar(?:\s+(\d{1,3}))?"
    r"|(\d{1,3})\s+invoice\s+terbesar)\b",
    re.IGNORECASE,
)
_CHAT_OVERDUE_RE = re.compile(
    r"\binvoice\s+(?:overdue|sudah\s+lewat\s+jatuh\s+tempo)\b",
    re.IGNORECASE,
)
_CHAT_NO_DUE_RE = re.compile(
    r"\binvoice\s+(?:tanpa|belum\s+ada)\s+jatuh\s+tempo\b", re.IGNORECASE,
)
_CHAT_WITH_NOTE_RE = re.compile(
    r"\binvoice\s+(?:dengan|ada)\s+catatan\b", re.IGNORECASE,
)
_CHAT_UNPAID_NOPAY_RE = re.compile(
    r"\binvoice\s+(?:belum\s+ada\s+pembayaran|belum\s+dibayar\s+sama\s+sekali)\b",
    re.IGNORECASE,
)
_CHAT_PAID_RE = re.compile(
    r"\binvoice\s+(?:sudah\s+dibayar|sudah\s+lunas)\b", re.IGNORECASE,
)
_CHAT_BY_STATUS_RE = re.compile(
    r"\binvoice\s+(?:status\s+)?(peringatan|lancar|lunas|cash|cpb)\b",
    re.IGNORECASE,
)
_CHAT_LATEST_RE = re.compile(
    r"\binvoice\s+terbaru\b|\b(\d{1,3})\s+invoice\s+terakhir\b",
    re.IGNORECASE,
)

_BASE_URL_CACHE_TTL_SECONDS = 0
_base_url_cache: tuple[float, str] | None = None
_base_url_lock = threading.Lock()


# ============================================================
# [CSV-BASEURL-LIVE] Resolusi base URL absolut
# ============================================================
def _extract_base_from_webhook_url(webhook_url: str) -> str:
    webhook = str(webhook_url or "").strip()
    if not webhook:
        return ""
    marker = "/whatsapp/webhook"
    idx = webhook.find(marker)
    if idx > 0:
        return webhook[:idx].rstrip("/")
    parsed = urlparse(webhook)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return ""

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})


def _is_public_base_url(url: str) -> bool:
    value = str(url or "").strip().lower()
    if not value:
        return False
    if not (value.startswith("http://") or value.startswith("https://")):
        return False
    try:
        host = (urlparse(value).hostname or "").strip().lower()
    except Exception:
        return False
    if not host:
        return False
    if host in _LOCAL_HOSTS:
        return False
    if host.startswith("127."):
        return False
    return True


def _query_openwa_webhook_base() -> str:
    try:
        from src.integrations.openwa_client import OpenWAClient
        client = OpenWAClient()
        result = client.webhooks()
    except Exception:
        return ""

    if isinstance(result, list):
        candidates = result
    elif isinstance(result, dict):
        data = result.get("data")
        if isinstance(data, list):
            candidates = data
        elif isinstance(data, dict):
            inner = data.get("data")
            candidates = inner if isinstance(inner, list) else [data]
        else:
            candidates = [result]
    else:
        return ""

    for item in candidates:
        if not isinstance(item, dict):
            continue
        url = (
            item.get("url")
            or item.get("webhookUrl")
            or item.get("webhook_url")
            or ""
        )
        base = _extract_base_from_webhook_url(url)
        if base:
            return base
    return ""



def _resolve_base_url() -> str:
    global _base_url_cache
    cached = _base_url_cache
    if cached is not None:
        cached_at, cached_url = cached
        if (time.monotonic() - cached_at) < _BASE_URL_CACHE_TTL_SECONDS:
            return cached_url

    with _base_url_lock:
        cached = _base_url_cache
        if cached is not None:
            cached_at, cached_url = cached
            if (time.monotonic() - cached_at) < _BASE_URL_CACHE_TTL_SECONDS:
                return cached_url
        resolved = _query_openwa_webhook_base()
        if not resolved:
            for key in ("PUBLIC_BASE_URL", "CHATBOT_MPA_API_URL"):
                value = os.getenv(key, "").strip()
                if value:
                    resolved = value.rstrip("/")
                    break
        if resolved and not _is_public_base_url(resolved):
            logger.warning(
                "[FIX-REQUEST01-LOCALHOST-URL] Base URL '%s' bukan URL "
                "publik (localhost/loopback); link download akan "
                "menampilkan 'hubungi admin'. Konfigurasikan "
                "PUBLIC_BASE_URL ke URL tunnel publik, atau pastikan "
                "webhook OpenWA terdaftar dengan URL publik.",
                resolved,
            )
            resolved = ""
        _base_url_cache = (time.monotonic(), resolved)
        return resolved


def _build_download_url(
    sheet: str,
    *,
    batch_index: int | None = None,
    sub_agent: str | None = None,
    base_url: str | None = None,
) -> str:
    base = (base_url if base_url is not None else _resolve_base_url()).strip()
    if not base:
        return ""
    base = base.rstrip("/")
    if not (base.startswith("http://") or base.startswith("https://")):
        return ""
    safe_sheet = quote(str(sheet or ""), safe="")
    if not safe_sheet:
        return ""

    url = f"{base}{EXPORT_PATH}/{safe_sheet}"
    if batch_index is not None:
        try:
            safe_batch = int(batch_index)
        except (TypeError, ValueError):
            safe_batch = None
        if safe_batch is not None and safe_batch >= 1:
            url += f"/{safe_batch}"

    if sub_agent:
        url += f"?sub_agent={quote(str(sub_agent), safe='')}"
    return url

def _build_range_download_url(
    sheet,
    start_date,
    end_date,
    *,
    sub_agent=None,
    base_url=None,
):
    base = (
        base_url if base_url is not None else _resolve_base_url()
    ).strip().rstrip("/")
    if not base or not (
        base.startswith("http://") or base.startswith("https://")
    ):
        return ""
    safe_sheet = quote(str(sheet or ""), safe="")
    if not safe_sheet:
        return ""
    url = "{}/invoice/xlsx-range/{}/{}/{}".format(
        base, safe_sheet, start_date, end_date
    )
    if sub_agent:
        url += "?sub_agent=" + quote(str(sub_agent), safe="")
    return url


def _safe_num(value: Any) -> Any:
    from src.services.derivasi import parse_number
    n = parse_number(value)
    if n is None:
        return 0
    try:
        f = float(n)
    except (TypeError, ValueError):
        return 0
    return int(f) if f.is_integer() else f


def _to_int_if_whole(value: float) -> Any:
    try:
        if float(value).is_integer():
            return int(value)
    except (TypeError, ValueError):
        pass
    return value


# ============================================================
# ColumnMap untuk query_filter
# ============================================================
_INVOICE_COL = qf.ColumnMap(
    date="tanggal",
    due="jatuh_tempo",
    sheet="sheet",
    sub_agent="sub_agen",
    agent="agen",
    status="status",
    outstanding="outstanding",
    total_invoice="total_invoice",
    payment="pembayaran",
    no_inv="no_inv",
    customer="nama_customer",
)

_INVOICE_SEARCH_COLUMNS = (
    "sheet", "sub_agen", "agen", "no_inv", "nama_customer", "mobil",
    "shift", "status",
)
_UI_CLIP = "📎"
_UI_CRYSTAL = "💎"
_UI_INFO = "ℹ️"
_UI_PEN = "✏️"

class InvoiceReport:
    """Laporan invoice — semua filter lewat `query_filter`."""

    FIELD_WIDTH = 16
    CSV_HEADERS: tuple[str, ...] = (
        "no_inv", "tanggal", "agen", "sub_agen", "kristal", "serut",
        "harga", "jumlah", "total", "jatuh_tempo",
    )

    DEFAULT_COLOR = "hijau"
    DEFAULT_NOTE = INVOICE_COLOR_MAP[DEFAULT_COLOR]["note"]

    def __init__(self, service=None, lookahead_days: int = DEFAULT_LOOKAHEAD_DAYS):
        self.service = service or InvoiceService()
        self.lookahead_days = max(int(lookahead_days or 0), 0)
        
    @classmethod
    def resolve_color(cls, value: Any) -> str:
        key = str(value or "").strip().lower()
        return key if key in INVOICE_COLOR_MAP else cls.DEFAULT_COLOR

    @classmethod
    def note_for_color(cls, color: Any) -> str:
        return INVOICE_COLOR_MAP[cls.resolve_color(color)]["note"]

    @classmethod
    def color_options(cls) -> list[dict[str, str]]:
        return [{"key": k, **v} for k, v in INVOICE_COLOR_MAP.items()]

    _norm = staticmethod(qf.norm)
    _to_number = staticmethod(qf.to_number)
    _parse_day_range = staticmethod(qf.parse_day_range)
    _format_due = staticmethod(lambda v: format_date(v, iso_search=True, serial=True))

    @classmethod
    def _is_unpaid(cls, row: dict[str, Any]) -> bool:
        return bool(row.get("outstanding"))

    @classmethod
    def _is_no_payment(cls, row: dict[str, Any]) -> bool:
        try:
            return float(row.get("pembayaran") or 0) == 0.0
        except (TypeError, ValueError):
            return False

    # ============================================================
    # [07-FORMAT]
    # ============================================================
    @staticmethod
    def _format_due_slash(value: Any) -> str:
        """Format `jatuh_tempo` → `DD/MM/YYYY` (format 04)."""
        parsed = parse_date(value, iso_search=True, serial=True)
        if parsed is not None:
            return parsed.strftime("%d/%m/%Y")
        return str(value or "").strip() or "-"

    @staticmethod
    def _format_date_dash(value: Any) -> str:
        """Format tanggal → `DD-MM-YYYY` (format 07)."""
        parsed = parse_date(value, iso_search=True, serial=True)
        if parsed is not None:
            return parsed.strftime("%d-%m-%Y")
        return str(value or "").strip() or "-"

    @staticmethod
    def _format_total_invoice(value: Any) -> str:
        """Format `total_invoice` → `Rp. xxx.xxx`."""
        n = qf.to_number(value)
        if n is None:
            return "Rp. 0"
        try:
            return f"Rp. {int(round(n)):,}".replace(",", ".")
        except (TypeError, ValueError, OverflowError):
            return "Rp. 0"

    @staticmethod
    def _format_idr_compact(value: Any) -> str:
        """Format untuk header summary → `Rp42.500.000` (tanpa spasi)."""
        n = qf.to_number(value)
        if n is None:
            return "Rp0"
        try:
            return f"Rp{int(round(n)):,}".replace(",", ".")
        except (TypeError, ValueError, OverflowError):
            return "Rp0"

    @staticmethod
    def _format_qty_sum(row: dict[str, Any]) -> str:
        total = (qf.to_number(row.get("kristal")) or 0.0) + (
            qf.to_number(row.get("serut")) or 0.0
        )
        try:
            return f"{int(round(total)):,}".replace(",", ".")
        except (TypeError, ValueError):
            return "0"

    # ============================================================
    # [REFACTOR-QUERY-FILTER] Pemilihan sheet multi-agen.
    # ============================================================
    def _select_sheets(
        self, all_sheets: list[str],
        parameter, parameter_type, filters: dict, sheet_name: str | None,
    ) -> list[str]:
        if sheet_name:
            return [sheet_name]

        name_query = None
        if parameter_type == "name" and parameter:
            name_query = str(parameter).strip()
        elif filters:
            name_query = (
                filters.get("nama_customer")
                or filters.get("customer")
                or filters.get("agen")
                or filters.get("sheet")
            )
        elif parameter and parameter_type in (None, "name") and not any(
            c.isdigit() for c in str(parameter)
        ):
            name_query = str(parameter).strip()

        if not name_query:
            return list(all_sheets)

        exact = next(
            (s for s in all_sheets if s.casefold() == str(name_query).casefold()),
            None,
        )
        if exact:
            return [exact]

        candidates = qf.search_sheets(
            all_sheets,
            {"q": name_query},
            extra_keys=("q",),
        )
        if candidates:
            return candidates

        return []

    # ============================================================
    # due_window — detail (skenario 11 / R11)
    # ============================================================
    def due_window(self, *, lookahead_days: int | None = None) -> dict[str, Any]:
        today = date.today()
        n = lookahead_days if lookahead_days is not None else self.lookahead_days
        cutoff = today + timedelta(days=n)

        overdue: list[dict[str, Any]] = []
        due_today: list[dict[str, Any]] = []
        due_soon: list[dict[str, Any]] = []

        for sheet in self.service.list_sheets():
            for row in self.service.business_rows(sheet, today=today):
                if not row.get("outstanding"):
                    continue
                due = parse_date(
                    row.get("jatuh_tempo"), iso_search=True, serial=True,
                )
                if due is None:
                    continue
                if due < today:
                    overdue.append(row)
                elif due == today:
                    due_today.append(row)
                elif due <= cutoff:
                    due_soon.append(row)

        rows = overdue + due_today + due_soon
        if not rows:
            return {
                "status": "SUCCESS",
                "message": "\n".join([
                    "🧾 *INVOICE JATUH TEMPO*",
                    f"{CAL} Overdue 0 · Hari ini 0 · Mendekati 0",
                    SEPARATOR_LIGHT,
                    "",
                    empty_state(
                        "Tidak ada invoice jatuh tempo / mendekati "
                        "jatuh tempo."
                    ),
                    SEPARATOR_LIGHT,
                ]),
            }
        return self._render_grouped(
            rows, "INVOICE JATUH TEMPO",
            f"Overdue {len(overdue)} · Hari ini {len(due_today)} · "
            f"Mendekati {len(due_soon)}",
        )

    def _collect_export(
        self,
        *,
        sheet_name: str,
        batch_index: int | None = None,
        sub_agent: str | None = None,
        no_inv: str | None = None,
        only_unpaid: bool = True,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if batch_index is not None or no_inv:
            batch_id = self.service.resolve_export_batch_id(
                sheet_name,
                batch_index,
                sub_agent=sub_agent,
                no_inv=no_inv,
            )
            detail = self.service.export_batch_detail(batch_id)
            headers: list[dict[str, Any]] = [detail["header"]]
            items: list[dict[str, Any]] = detail["items"]
        else:
            detail = self.service.export_sheet_detail(
                sheet_name,
                sub_agent=sub_agent,
                only_unpaid=only_unpaid,
            )
            headers = detail["headers"]
            items = detail["items"]

        if not headers:
            return [], []
        
        header_by_bid: dict[str, dict[str, Any]] = {
            str(h.get("batch_id") or "").strip(): h
            for h in headers
            if str(h.get("batch_id") or "").strip()
        }

        tanggal_terbit_by_bid: dict[str, str | None] = {}
        for it in items:
            bid = it["batch_id"]
            if bid in tanggal_terbit_by_bid:
                continue
            raw = it.get("jatuh_tempo")
            raw_clean = (
                str(raw).strip() if raw and str(raw).strip() else None
            )
            fallback: str | None = None
            h = header_by_bid.get(bid)
            if h is not None:
                ts = h.get("tanggal_selesai")
                if ts is not None and str(ts).strip():
                    fallback = str(ts).strip()
            tanggal_terbit_by_bid[bid] = fallback or raw_clean

        rows: list[dict[str, Any]] = []
        for it in items:
            h = header_by_bid.get(it["batch_id"])
            if h is None:
                continue
            is_unpaid = bool(h["is_unpaid"])
            rows.append({
                "sheet":         h["nama_agen"],
                "agen":          h["nama_agen"],
                "sub_agen":      h["sub_agen"],
                "nama_customer": h["nama_customer"],
                "batch_id":      h["batch_id"],
                "batch_index":   h["batch_index"],
                "no_inv":        h["no_inv"],
                "tanggal":       it["tanggal"],
                "kristal":       it["kristal"],
                "serut":         it["serut"],
                "harga":         it["harga"],
                "jumlah":        _safe_num(it["jumlah"]),
                "total":         float(h["total_invoice"] or 0),
                "total_invoice": float(h["total_invoice"] or 0),
                "pembayaran":    float(h["total_pembayaran"] or 0),
                "outstanding":   float(h["outstanding"] or 0),
                "is_unpaid":     is_unpaid,
                "jatuh_tempo":   h["jatuh_tempo"],
                "status":        "BELUM_LUNAS" if is_unpaid else "LUNAS",
                "catatan":       "",
                "fifo_source":   h.get("fifo_source"),
                "tanggal_terbit_invoice": tanggal_terbit_by_bid.get(
                    h["batch_id"]
                ),
                "batch_tanggal_mulai":   h.get("tanggal_mulai"),
                "batch_tanggal_selesai": h.get("tanggal_selesai"),
                "batch_termin_hari":     h.get("termin_hari"),
            })
        return headers, rows
    
    # ============================================================
    # DATA COLLECTION
    # ============================================================
    def _collect(
        self,
        parameter=None,
        parameter_type=None,
        *,
        sheet_name=None,
        sub_agent=None,
        filters=None,
        only_unpaid: bool = True,
        only_no_payment: bool = False,
        batch_index: int | None = None,
        no_inv: str | None = None,
        detail: bool = True,
    ) -> list[dict[str, Any]]:
        filters = dict(filters or {})
        all_sheets = self.service.list_sheets()
        selected = self._select_sheets(
            all_sheets, parameter, parameter_type, filters, sheet_name
        )

        rows: list[dict[str, Any]] = []
        for sheet in selected:
            if detail:
                rows.extend(self.service.business_rows(
                    sheet, sub_agent=sub_agent, expand=True,
                ))
            else:
                rows.extend(self.service.business_rows(
                    sheet, sub_agent=sub_agent,
                ))

        if batch_index is not None:
            try:
                target_batch = int(batch_index)
            except (TypeError, ValueError):
                target_batch = None
            if target_batch is not None:
                rows = [
                    r for r in rows
                    if int(r.get("batch_index") or 0) == target_batch
                ]
                
        if sub_agent and batch_index is not None:
            try:
                target_batch = int(batch_index)
            except (TypeError, ValueError):
                target_batch = None
            if target_batch is not None:
                unique_batch_ids = {
                    str(r.get("batch_id") or "").strip() for r in rows
                } - {""}
                if len(unique_batch_ids) > 1:
                    expected_no_inv = self.service._make_no_inv(
                        str(sub_agent).strip(), target_batch,
                    ).upper()
                    rows = [
                        r for r in rows
                        if str(r.get("no_inv") or "").strip().upper()
                        == expected_no_inv
                    ]

        if no_inv:
            target_no_inv = str(no_inv).strip()
            if target_no_inv:
                rows = [
                    r for r in rows
                    if str(r.get("no_inv") or "").strip() == target_no_inv
                ]
        return rows

    def _fetch_all_cycle_rows(self, today: date | None = None) -> list[dict[str, Any]]:
        """Fetch semua baris cycle-level dari seluruh sheet (expand=False)."""
        today = today or date.today()
        out: list[dict[str, Any]] = []
        for sheet in self.service.list_sheets():
            try:
                out.extend(self.service.business_rows(sheet, today=today))
            except Exception:
                continue
        return out

    # ============================================================
    # EXPORT CSV
    # ============================================================
    @staticmethod
    def _csv_cell(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, (int, float)):
            if float(value).is_integer():
                return str(int(value))
            return f"{float(value):.2f}"
        return str(value)

    @staticmethod
    def _format_csv_date(value: Any) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        parsed = parse_date(text, iso_search=True, serial=True)
        if parsed is None:
            return text
        return parsed.strftime("%d-%m-%Y")

    @classmethod
    def _row_to_csv_dict(cls, row: dict[str, Any]) -> dict[str, str]:
        out: dict[str, str] = {}
        for header in cls.CSV_HEADERS:
            value = row.get(header)
            if header in ("tanggal", "jatuh_tempo"):
                out[header] = cls._format_csv_date(value)
            else:
                out[header] = cls._csv_cell(value)
        return out

    def export_csv(
        self, parameter=None, parameter_type=None, *,
        sheet_name=None, sub_agent=None, filters=None,
        delimiter: str = ",", only_unpaid: bool = True,
        only_no_payment: bool = False,
        batch_index: int | None = None, no_inv: str | None = None,
    ) -> str:
        rows = self._collect(
            parameter, parameter_type,
            sheet_name=sheet_name, sub_agent=sub_agent, filters=filters,
            only_unpaid=only_unpaid, only_no_payment=only_no_payment,
            batch_index=batch_index, no_inv=no_inv, detail=True,
        )
        buffer = io.StringIO()
        writer = csv.DictWriter(
            buffer, fieldnames=list(self.CSV_HEADERS),
            delimiter=delimiter, quoting=csv.QUOTE_MINIMAL,
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(self._row_to_csv_dict(row))
        return buffer.getvalue()
    
    def export_excel_range(
        self, sheet_name, start_date, end_date, *,
        sub_agent=None, note=None, color=None,
    ) -> bytes:
        raw_sheet = str(sheet_name or "")
        display_sheet = raw_sheet.strip()
        if not display_sheet:
            raise ValueError("sheet_name wajib diisi.")

        rows = self.service.staging_rows_range(
            raw_sheet, start_date, end_date, sub_agent=sub_agent,
        )
        if not rows:
            raise ValueError(
                "Tidak ada transaksi {} pada {} s/d {}.".format(
                    display_sheet, start_date, end_date
                )
            )

        if note is None:
            note = self.note_for_color(color)
        header_fill_hex = _COLOR_FILL_HEX.get(
            self.resolve_color(color), "E0457B"
        )

        return self._write_excel_workbook(
            rows,
            header_fill_hex=header_fill_hex,
            note=note,
            grand_total_override=sum(
                float(_safe_num(r.get("jumlah"))) for r in rows
            ),
            sub_agen_display=sub_agent or "",
        )


    # ============================================================
    # EXPORT EXCEL
    # ============================================================    
    def export_excel(
        self, parameter=None, parameter_type=None, *,
        sheet_name=None, sub_agent=None, filters=None,
        only_unpaid: bool = True, batch_index: int | None = None,
        no_inv: str | None = None, note: str | None = None,
        color: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> bytes:
        from openpyxl import Workbook
        from openpyxl.styles import (
            Alignment, Border, Font, PatternFill, Side,
        )

        # ------------------------------------------------------------------
        # 1. Validasi cakupan (1 batch = 1 file).
        # ------------------------------------------------------------------
        target_sheet = str(sheet_name or "").strip()
        if not target_sheet:
            raise ValueError(
                "sheet_name wajib diisi. Export Excel = 1 batch per file."
            )
        if batch_index is None and not no_inv:
            raise ValueError(
                "batch_index atau no_inv wajib diisi. Export Excel "
                "= 1 batch per file; mode sheet-wide tidak didukung."
            )

        today = date.today()

        use_virtual = date_from is not None or date_to is not None

        try:
            if use_virtual:
                batches = self.service.virtual_batch_rows(
                    target_sheet,
                    date_from=date_from,
                    date_to=date_to,
                    sub_agent=sub_agent,
                    today=today,
                )
            else:
                batches = self.service.business_rows(
                    target_sheet, today=today,
                )
        except Exception as exc:
            raise ValueError(
                f"Ledger batch '{target_sheet}' tidak dapat diakses: {exc}"
            ) from exc

        try:
            idx_target = (
                int(batch_index) if batch_index is not None else None
            )
        except (TypeError, ValueError):
            idx_target = None
        no_inv_target = str(no_inv).strip() if no_inv else ""
        sub_target = str(sub_agent).strip() if sub_agent else ""

        matched_batches: list[dict[str, Any]] = []
        for b in batches:
            if idx_target is not None:
                if int(b.get("batch_index") or 0) != idx_target:
                    continue
            if no_inv_target:
                if str(b.get("no_inv") or "").strip() != no_inv_target:
                    continue
            if not use_virtual and sub_target:
                if str(b.get("sub_agen") or "").strip() != sub_target:
                    continue
            matched_batches.append(b)

        if not matched_batches:
            raise ValueError(
                f"Batch tidak ditemukan untuk sheet='{target_sheet}' "
                f"batch_index={batch_index!r} no_inv={no_inv!r} "
                f"sub_agent={sub_agent!r} "
                f"date_range=({date_from}, {date_to})."
            )
        if len(matched_batches) > 1:
            _ambiguous_sub = sorted({
                str(b.get("sub_agen") or "").strip()
                for b in matched_batches
                if str(b.get("sub_agen") or "").strip()
            })
            raise ValueError(
                f"Parameter export ambigu untuk sheet='{target_sheet}' "
                f"batch_index={batch_index!r}: {len(matched_batches)} "
                f"batch cocok (sub_agen: {_ambiguous_sub}). Sertakan "
                f"`sub_agent` atau `no_inv` yang lebih spesifik."
            )
        target_batch: dict[str, Any] = matched_batches[0]

        if only_unpaid and not bool(target_batch.get("is_unpaid")):
            raise ValueError(
                f"Batch {target_batch.get('batch_index')} "
                f"({target_batch.get('no_inv')}) sudah LUNAS; "
                f"export unpaid tidak menghasilkan file."
            )

        target_bid = target_batch.get("batch_id")

        if use_virtual:
            try:
                detail = self.service.virtual_batch_detail(
                    target_sheet,
                    str(target_bid),
                    date_from=date_from,
                    date_to=date_to,
                )
            except Exception as exc:  # noqa: BLE001
                raise ValueError(
                    f"Ledger transaksi virtual '{target_sheet}' tidak "
                    f"dapat diakses: {exc}"
                ) from exc
            tx_rows: list[dict[str, Any]] = list(detail.get("items") or [])
        else:
            try:
                tx_all = self.service.business_rows(
                    target_sheet, today=today, expand=True,
                )
            except Exception as exc:  # noqa: BLE001
                raise ValueError(
                    f"Ledger transaksi '{target_sheet}' tidak dapat diakses: "
                    f"{exc}"
                ) from exc
            tx_rows = [
                t for t in tx_all if t.get("batch_id") == target_bid
            ]
        
        tx_rows.sort(
            key=lambda r: parse_date(
                r.get("tanggal"), iso_search=True, serial=True,
            ) or date.min
        )

        # ------------------------------------------------------------------
        # 4. Note bank & warna header.
        # ------------------------------------------------------------------
        if note is None:
            note = self.note_for_color(color)
        color_key = self.resolve_color(color)
        header_fill_hex = _COLOR_FILL_HEX.get(color_key, "E0457B")

        # ------------------------------------------------------------------
        # 5. Workbook + style.
        # ------------------------------------------------------------------
        wb = Workbook()
        ws = wb.active
        ws.title = "Invoice"

        header_fill = PatternFill(
            start_color=header_fill_hex,
            end_color=header_fill_hex,
            fill_type="solid",
        )
        header_font = Font(bold=True, color="000000", size=11)
        total_font = Font(bold=True, italic=True)
        note_font = Font(bold=True, italic=True, size=10)
        center_align = Alignment(
            horizontal="center", vertical="center", wrap_text=True,
        )
        right_align = Alignment(horizontal="right", vertical="center")
        left_align = Alignment(horizontal="left", vertical="center")
        thin = Side(border_style="thin", color="000000")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        rp_format = '"Rp"#,##0'
        qty_format = "#,##0"

        def _fmt_date(v: Any) -> str:
            if v is None or str(v).strip() == "":
                return "-"
            d = parse_date(str(v).strip(), iso_search=True, serial=True)
            return d.strftime("%d-%m-%Y") if d else str(v).strip()

        ws.merge_cells("A1:A2"); ws["A1"] = "TANGGAL"
        ws["B1"] = "NAMA"; ws["B2"] = "AGEN"
        ws.merge_cells("C1:C2"); ws["C1"] = "KRISTAL"
        ws.merge_cells("D1:D2"); ws["D1"] = "SERUT"
        ws.merge_cells("E1:E2"); ws["E1"] = "HARGA"
        ws.merge_cells("F1:F2"); ws["F1"] = "JUMLAH"

        for r in (1, 2):
            for c in range(1, 7):
                cell = ws.cell(row=r, column=c)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = center_align
                cell.border = border

        ws.row_dimensions[1].height = 22
        ws.row_dimensions[2].height = 22

        data_start = 3
        sum_kristal = 0.0
        sum_serut = 0.0
        sum_jumlah = 0.0

        sub_agen_display = str(target_batch.get("sub_agen") or "").strip()

        if tx_rows:
            for i, t in enumerate(tx_rows):
                r = data_start + i
                kristal = _safe_num(t.get("kristal"))
                serut = _safe_num(t.get("serut"))
                harga = _safe_num(t.get("harga"))
                jumlah = _safe_num(t.get("jumlah"))

                sum_kristal += float(kristal or 0)
                sum_serut += float(serut or 0)
                sum_jumlah += float(jumlah or 0)

                ws.cell(
                    row=r, column=1,
                    value=_fmt_date(t.get("tanggal")),
                )
                ws.cell(
                    row=r, column=2,
                    value=sub_agen_display if i == 0 else None,
                )
                ws.cell(row=r, column=3, value=kristal)
                ws.cell(row=r, column=4, value=serut)
                ws.cell(row=r, column=5, value=harga)
                ws.cell(row=r, column=6, value=jumlah)

                for c in range(1, 7):
                    cell = ws.cell(row=r, column=c)
                    cell.border = border
                    cell.alignment = (
                        right_align if c in (3, 4, 5, 6) else center_align
                    )

                ws.cell(row=r, column=3).number_format = qty_format
                ws.cell(row=r, column=4).number_format = qty_format
                ws.cell(row=r, column=5).number_format = rp_format
                ws.cell(row=r, column=6).number_format = rp_format

            data_end = data_start + len(tx_rows) - 1
            if data_end > data_start:
                ws.merge_cells(
                    start_row=data_start, start_column=2,
                    end_row=data_end, end_column=2,
                )
        else:
            data_end = data_start - 1

        total_row = data_end + 1
        ws.merge_cells(
            start_row=total_row, start_column=1,
            end_row=total_row, end_column=2,
        )
        ws.cell(row=total_row, column=1, value="TOTAL")
        ws.cell(row=total_row, column=1).font = total_font
        ws.cell(row=total_row, column=1).alignment = center_align
        ws.cell(row=total_row, column=3, value=sum_kristal)
        ws.cell(row=total_row, column=3).font = total_font
        ws.cell(row=total_row, column=3).number_format = qty_format
        ws.cell(row=total_row, column=3).alignment = right_align
        ws.cell(row=total_row, column=6, value=sum_jumlah)
        ws.cell(row=total_row, column=6).font = total_font
        ws.cell(row=total_row, column=6).number_format = rp_format
        ws.cell(row=total_row, column=6).alignment = right_align
        for c in range(1, 7):
            ws.cell(row=total_row, column=c).border = border

        try:
            grand_total = float(target_batch.get("total_invoice") or 0)
        except (TypeError, ValueError):
            grand_total = sum_jumlah

        grand_row = total_row + 1
        ws.merge_cells(
            start_row=grand_row, start_column=1,
            end_row=grand_row, end_column=5,
        )
        ws.cell(row=grand_row, column=1, value="TOTAL")
        ws.cell(row=grand_row, column=1).font = total_font
        ws.cell(row=grand_row, column=1).alignment = center_align
        ws.cell(row=grand_row, column=6, value=grand_total)
        ws.cell(row=grand_row, column=6).font = total_font
        ws.cell(row=grand_row, column=6).number_format = rp_format
        ws.cell(row=grand_row, column=6).alignment = right_align
        for c in range(1, 7):
            ws.cell(row=grand_row, column=c).border = border

        note_row = grand_row + 1
        ws.merge_cells(
            start_row=note_row, start_column=1,
            end_row=note_row, end_column=6,
        )
        ws.cell(row=note_row, column=1, value=str(note))
        ws.cell(row=note_row, column=1).font = note_font
        ws.cell(row=note_row, column=1).alignment = left_align
        for c in range(1, 7):
            ws.cell(row=note_row, column=c).border = border

        ws.column_dimensions["A"].width = 14
        ws.column_dimensions["B"].width = 22
        ws.column_dimensions["C"].width = 10
        ws.column_dimensions["D"].width = 8
        ws.column_dimensions["E"].width = 12
        ws.column_dimensions["F"].width = 16

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
        
    def _write_excel_workbook(
        self,
        tx_rows: list[dict[str, Any]],
        *,
        header_fill_hex: str,
        note: str,
        grand_total_override: float | None = None,
        sub_agen_display: str = "",
    ) -> bytes:
        from openpyxl import Workbook
        from openpyxl.styles import (
            Alignment, Border, Font, PatternFill, Side,
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "Invoice"

        header_fill = PatternFill(
            start_color=header_fill_hex,
            end_color=header_fill_hex,
            fill_type="solid",
        )
        header_font = Font(bold=True, color="000000", size=11)
        total_font = Font(bold=True, italic=True)
        note_font = Font(bold=True, italic=True, size=10)
        center_align = Alignment(
            horizontal="center", vertical="center", wrap_text=True,
        )
        right_align = Alignment(horizontal="right", vertical="center")
        left_align = Alignment(horizontal="left", vertical="center")
        thin = Side(border_style="thin", color="000000")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        rp_format = '"Rp"#,##0'
        qty_format = "#,##0"

        def _fmt_date(v: Any) -> str:
            if v is None or str(v).strip() == "":
                return "-"
            d = parse_date(str(v).strip(), iso_search=True, serial=True)
            return d.strftime("%d-%m-%Y") if d else str(v).strip()

        ws.merge_cells("A1:A2"); ws["A1"] = "TANGGAL"
        ws["B1"] = "NAMA"; ws["B2"] = "AGEN"
        ws.merge_cells("C1:C2"); ws["C1"] = "KRISTAL"
        ws.merge_cells("D1:D2"); ws["D1"] = "SERUT"
        ws.merge_cells("E1:E2"); ws["E1"] = "HARGA"
        ws.merge_cells("F1:F2"); ws["F1"] = "JUMLAH"

        for r in (1, 2):
            for c in range(1, 7):
                cell = ws.cell(row=r, column=c)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = center_align
                cell.border = border

        ws.row_dimensions[1].height = 22
        ws.row_dimensions[2].height = 22

        data_start = 3
        sum_kristal = 0.0
        sum_serut = 0.0
        sum_jumlah = 0.0

        if tx_rows:
            for i, t in enumerate(tx_rows):
                r = data_start + i
                kristal = _safe_num(t.get("kristal"))
                serut = _safe_num(t.get("serut"))
                harga = _safe_num(t.get("harga"))
                jumlah = _safe_num(t.get("jumlah"))

                sum_kristal += float(kristal or 0)
                sum_serut += float(serut or 0)
                sum_jumlah += float(jumlah or 0)

                ws.cell(row=r, column=1,
                        value=_fmt_date(t.get("tanggal")))
                ws.cell(row=r, column=2,
                        value=sub_agen_display if i == 0 else None)
                ws.cell(row=r, column=3, value=kristal)
                ws.cell(row=r, column=4, value=serut)
                ws.cell(row=r, column=5, value=harga)
                ws.cell(row=r, column=6, value=jumlah)

                for c in range(1, 7):
                    cell = ws.cell(row=r, column=c)
                    cell.border = border
                    cell.alignment = (
                        right_align if c in (3, 4, 5, 6)
                        else center_align
                    )

                ws.cell(row=r, column=3).number_format = qty_format
                ws.cell(row=r, column=4).number_format = qty_format
                ws.cell(row=r, column=5).number_format = rp_format
                ws.cell(row=r, column=6).number_format = rp_format

            data_end = data_start + len(tx_rows) - 1
            if data_end > data_start:
                ws.merge_cells(
                    start_row=data_start, start_column=2,
                    end_row=data_end, end_column=2,
                )
        else:
            data_end = data_start - 1

        total_row = data_end + 1
        ws.merge_cells(
            start_row=total_row, start_column=1,
            end_row=total_row, end_column=2,
        )
        ws.cell(row=total_row, column=1, value="TOTAL")
        ws.cell(row=total_row, column=1).font = total_font
        ws.cell(row=total_row, column=1).alignment = center_align
        ws.cell(row=total_row, column=3, value=sum_kristal)
        ws.cell(row=total_row, column=3).font = total_font
        ws.cell(row=total_row, column=3).number_format = qty_format
        ws.cell(row=total_row, column=3).alignment = right_align
        ws.cell(row=total_row, column=6, value=sum_jumlah)
        ws.cell(row=total_row, column=6).font = total_font
        ws.cell(row=total_row, column=6).number_format = rp_format
        ws.cell(row=total_row, column=6).alignment = right_align
        for c in range(1, 7):
            ws.cell(row=total_row, column=c).border = border

        grand_total = (
            grand_total_override
            if grand_total_override is not None
            else sum_jumlah
        )
        grand_row = total_row + 1
        ws.merge_cells(
            start_row=grand_row, start_column=1,
            end_row=grand_row, end_column=5,
        )
        ws.cell(row=grand_row, column=1, value="TOTAL")
        ws.cell(row=grand_row, column=1).font = total_font
        ws.cell(row=grand_row, column=1).alignment = center_align
        ws.cell(row=grand_row, column=6, value=grand_total)
        ws.cell(row=grand_row, column=6).font = total_font
        ws.cell(row=grand_row, column=6).number_format = rp_format
        ws.cell(row=grand_row, column=6).alignment = right_align
        for c in range(1, 7):
            ws.cell(row=grand_row, column=c).border = border

        note_row = grand_row + 1
        ws.merge_cells(
            start_row=note_row, start_column=1,
            end_row=note_row, end_column=6,
        )
        ws.cell(row=note_row, column=1, value=str(note))
        ws.cell(row=note_row, column=1).font = note_font
        ws.cell(row=note_row, column=1).alignment = left_align
        for c in range(1, 7):
            ws.cell(row=note_row, column=c).border = border

        ws.column_dimensions["A"].width = 14
        ws.column_dimensions["B"].width = 22
        ws.column_dimensions["C"].width = 10
        ws.column_dimensions["D"].width = 8
        ws.column_dimensions["E"].width = 12
        ws.column_dimensions["F"].width = 16

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    # ============================================================
    # RENDER (detail per row — tidak berubah)
    # ============================================================
    @classmethod
    def _status_emoji(cls, status: str) -> str:
        return _STATUS_EMOJI.get(str(status or "").strip().upper(), "•")

    @staticmethod
    def _termin_label(row: dict[str, Any]) -> str:
        batch_index = row.get("batch_index")
        if batch_index in (None, ""):
            return "-"
        return f"Batch {batch_index}"

    @classmethod
    def _render_row(cls, row: dict[str, Any], *, base_url: str = "") -> list[str]:
        width = cls.FIELD_WIDTH
        sheet = str(row.get("sheet") or "-")
        sub_agen = str(row.get("sub_agen") or row.get("agen") or "-")
        status = str(row.get("status") or "-")
        emoji = cls._status_emoji(status)
        jatuh_tempo = (
            cls._format_due(row.get("jatuh_tempo"))
            if row.get("jatuh_tempo") else "Belum Di Input Admin"
        )

        lines: list[str] = [
            f"{_UI_CLIP} *{sheet}*",
            field_line(USER, "Nama agen", sheet, width=width),
            field_line(_UI_CLIP, "Nama Customer", sub_agen, width=width),
            field_line(RECEIPT, "No. Invoice", row.get("no_inv") or "-", width=width),
            field_line(PAGE, "Termin/siklus", cls._termin_label(row), width=width),
            field_line(CAL, "Invoice Terbit",
                    format_date(row.get("tanggal_terbit_invoice"),
                                iso_search=True, serial=True),
                    width=width),
            field_line(MONEY, "Pembayaran",
                    format_idr(row.get("pembayaran")), width=width),
            field_line(MONEY, "Total Invoice",
                    format_idr(row.get("total_invoice")), width=width),
            field_line(MONEY, "Sisa Tagihan",
                    format_idr(row.get("outstanding")), width=width),
            field_line(CAL, "Jatuh Tempo", jatuh_tempo, width=width),
            field_line(_UI_INFO, "Status", f"{emoji} {status}", width=width),
            field_line(_UI_PEN, "Catatan", row.get("catatan") or "-", width=width),
        ]

        url = _build_download_url(
            sheet,
            batch_index=row.get("batch_index"),
            sub_agent=row.get("sub_agen"),
            base_url=base_url,
        )
        if url:
            lines.append(f"{INBOX} *Download Excel*: {url}")
        else:
            lines.append(
                f"{INBOX} *Download Excel*: hubungi admin "
                "(base URL publik belum dikonfigurasi)."
            )
        if row.get("warning"):
            lines.append(f"{WARN_PRE}Peringatan: cek status & catatan invoice ini.")
        lines.append(SEPARATOR_LIGHT)
        return lines

    @classmethod
    def _render_grouped(
        cls, rows: list[dict[str, Any]],
        heading: str, period_label: str = "Hari Ini",
    ) -> dict[str, Any]:
        header = [
            f"🧾 *{heading}*",
            f"{CAL} {period_label}",
            SEPARATOR_LIGHT,
            "",
        ]

        if not rows:
            return {
                "status": "SUCCESS",
                "message": "\n".join(
                    header + [
                        empty_state(
                            "Tidak ada invoice belum lunas untuk "
                            "periode yang diminta."
                        ),
                        SEPARATOR_LIGHT,
                    ]
                ),
            }

        base_url = _resolve_base_url()
        lines = list(header)
        shown = rows[:MAX_DISPLAY]
        for idx, row in enumerate(shown):
            lines.extend(cls._render_row(row, base_url=base_url))
            if idx < len(shown) - 1:
                lines.append("")
        if len(rows) > MAX_DISPLAY:
            lines.append(more_items(len(rows) - MAX_DISPLAY, "invoice"))
            lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    @classmethod
    def _render_compact_list(
        cls,
        rows: list[dict[str, Any]],
        heading: str,
        period_label: str = "Hari Ini",
        *,
        page: int = 1,
        page_size: int = MAX_DISPLAY,
    ) -> dict[str, Any]:
        header = [f"🧾 *{heading}*", f"{CAL} {period_label}"]

        total = len(rows)
        if total == 0:
            return {
                "status": "SUCCESS",
                "message": "\n".join(
                    header
                    + [empty_state(
                        "Tidak ada invoice untuk filter yang diminta."
                    )]
                ),
            }

        try:
            page = max(int(page), 1)
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = max(int(page_size), 1)
        except (TypeError, ValueError):
            page_size = MAX_DISPLAY

        total_pages = max((total + page_size - 1) // page_size, 1)
        if page > total_pages:
            page = total_pages
        start_idx = (page - 1) * page_size
        end_idx = min(start_idx + page_size, total)
        shown = rows[start_idx:end_idx]

        lines = list(header)
        for i, row in enumerate(shown, start=start_idx + 1):
            no_inv = str(row.get("no_inv") or "-").strip()
            total_str = cls._format_total_invoice(row.get("total_invoice"))
            jt_raw = row.get("jatuh_tempo")
            if jt_raw and str(jt_raw).strip():
                jt_str = cls._format_due_slash(jt_raw)
                lines.append(f"{i}. {jt_str}, {no_inv}, {total_str}")
            else:
                lines.append(f"{i}. {no_inv}, {total_str}")

        lines.append("")
        if total_pages > 1:
            lines.append(
                f"📄 Halaman {page}/{total_pages} · Total {total} invoice"
            )
            lines.append(
                f"Ketik nomor halaman (1-{total_pages}) untuk pindah"
            )
            lines.append(
                "Ketik *detail <nomor>* untuk lihat detail invoice"
            )
        else:
            lines.append(
                f"Ketik nomor item (1-{total}) untuk lihat detail"
            )

        return {
            "status": "SUCCESS",
            "message": "\n".join(lines).rstrip(),
            "compact_pagination": {
                "page":         page,
                "page_size":    page_size,
                "total":        total,
                "total_pages":  total_pages,
                "start":        start_idx + 1,
                "end":          end_idx,
            },
        }

    @classmethod
    def _render_simple_list(
        cls,
        rows: list[dict[str, Any]],
        heading: str,
        period_label: str,
        *,
        formatter: Callable[[int, dict[str, Any]], str] | None = None,
        header_extra: list[str] | None = None,
        footer: list[str] | None = None,
        limit: int = MAX_DISPLAY,
        empty_message: str | None = None,
        separator_between_rows: bool = False,
        close_separator: bool = True,
    ) -> dict[str, Any]:
        header = [f"🧾 *{heading}*", f"{CAL} {period_label}"]
        if header_extra:
            header.extend(header_extra)
        header.append(SEPARATOR_LIGHT)

        if not rows:
            lines = list(header)
            lines.append("")
            lines.append(
                empty_state(
                    empty_message
                    or "Tidak ada invoice untuk filter yang diminta."
                )
            )
            return {"status": "SUCCESS", "message": "\n".join(lines)}

        lines = list(header)
        shown = rows[:limit]
        for i, row in enumerate(shown, start=1):
            if i > 1 and separator_between_rows:
                lines.append(SEPARATOR_LIGHT)
            if formatter is not None:
                lines.append(formatter(i, row))
            else:
                lines.append(cls._default_row_fmt(i, row))
        if len(rows) > limit:
            lines.append(more_items(len(rows) - limit, "invoice"))
        if footer:
            lines.append(SEPARATOR_LIGHT)
            lines.extend(footer)
            lines.append(SEPARATOR_LIGHT)
        elif close_separator:
            lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    @classmethod
    def _default_row_fmt(cls, i: int, row: dict[str, Any]) -> str:
        no_inv = str(row.get("no_inv") or "-").strip()
        total = cls._format_total_invoice(row.get("total_invoice"))
        dt = cls._format_date_dash(
            row.get("jatuh_tempo") or row.get("tanggal")
        )
        status = str(row.get("status") or "-")
        emoji = cls._status_emoji(status)
        return f"{i}. {no_inv} · {total} · {dt} · {emoji} {status}"
    
    
    def _render_custom_range(self, agen_name, filters):
        from collections import defaultdict

        sheet, sub_agen_filter = self.service.resolve_agen_or_customer(
            agen_name
        )
        if sheet is None:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Agen/Customer '{}' tidak ditemukan di ledger B.".format(
                        agen_name
                    )
                ),
            }

        start = str(filters.get("start_date") or "").strip()
        end = str(filters.get("end_date") or "").strip()
        if not start or not end:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Rentang tanggal tidak terdeteksi. Contoh: "
                    "'dari 12-10-2026 sampai 17-10-2026'."
                ),
            }

        try:
            rows = self.service.staging_rows_range(
                sheet, start, end, sub_agent=sub_agen_filter,
            )
        except ValueError as exc:
            return {
                "status": "SUCCESS",
                "message": empty_state(str(exc)),
            }

        if not rows:
            label = (
                "customer '{}'".format(agen_name)
                if sub_agen_filter else sheet
            )
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada transaksi {} pada {} s/d {}.".format(
                        label, start, end
                    )
                ),
            }

        by_cust: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            cust = str(r.get("nama_customer") or "").strip() or sheet
            by_cust[cust].append(r)

        base_url = _resolve_base_url()
        termin_raw, _duedate_raw = self.service._read_agen_termin(sheet)
        termin_hari = (
            int(termin_raw) if termin_raw is not None else 30
        )

        def _num(v):
            n = qf.to_number(v)
            return float(n) if n is not None else 0.0

        lines = [
            "INVOICE {}".format(sheet.upper()),
            "Periode: {} s/d {}".format(start, end),
            "Total: {} transaksi - {} sub-agen".format(
                len(rows), len(by_cust)
            ),
            SEPARATOR_LIGHT,
            "",
        ]

        grand_inv = 0.0
        grand_byr = 0.0
        grand_out = 0.0

        cust_keys = sorted(by_cust.keys(), key=lambda s: s.casefold())
        for idx, cust in enumerate(cust_keys):
            cust_rows = by_cust[cust]
            total_inv = sum(_num(r.get("jumlah")) for r in cust_rows)
            total_byr = sum(_num(r.get("pembayaran")) for r in cust_rows)
            outstanding = total_inv - total_byr

            grand_inv += total_inv
            grand_byr += total_byr
            grand_out += outstanding

            url = _build_range_download_url(
                sheet, start, end,
                sub_agent=cust,
                base_url=base_url,
            )

            lines.append(f"{_UI_CLIP} *{sheet}*")
            lines.append(field_line(USER, "Nama agen", sheet, width=16))
            lines.append(field_line(
                _UI_CLIP, "Nama Customer", cust, width=16,
            ))
            lines.append(field_line(
                CAL, "Invoice Mulai", start, width=16,
            ))
            lines.append(field_line(
                CAL, "Invoice Akhir", end, width=16,
            ))
            lines.append(field_line(
                PAGE, "Termin/siklus",
                f"{termin_hari} hari", width=16,
            ))
            lines.append(field_line(
                MONEY, "Total Invoice",
                format_idr(total_inv), width=16,
            ))
            if url:
                lines.append(f"{INBOX} *Download Excel*: {url}")
            else:
                lines.append(
                    f"{INBOX} *Download Excel*: Informasikan Ke Developer "
                    "(base URL publik belum dikonfigurasi)."
                )
            lines.append(SEPARATOR_LIGHT)
            if idx < len(cust_keys) - 1:
                lines.append("")

        lines.extend([
            SEPARATOR_LIGHT,
            "Grand Total Invoice : {}".format(format_idr(grand_inv)),
            "Grand Total Bayar   : {}".format(format_idr(grand_byr)),
            "Grand Outstanding   : {}".format(format_idr(grand_out)),
            SEPARATOR_LIGHT,
        ])
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    def _invoice_filtered_rows(
        self,
        mode: str,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        today = date.today()
        mode_norm = str(mode or "outstanding").strip().lower()
        if mode_norm == "due_today":
            period = qf.Period(
                date(2000, 1, 1), today, "Hari Ini", qf.PERIOD_DUE_DATE,
            )
        elif mode_norm == "due_soon":
            n = max(int(self.lookahead_days), 0)
            period = qf.Period(
                date(2000, 1, 1),
                today + timedelta(days=n),
                f"{n} Hari Ke Depan",
                qf.PERIOD_DUE_SOON,
            )
        else:
            period = qf.Period(None, None, "Belum Lunas", "")
            mode_norm = "outstanding"

        merged_filters: dict[str, Any] = {"hanya_belum_lunas": True}
        if filters:
            for key in ("nama_customer", "customer", "agen", "sheet", "q"):
                value = filters.get(key)
                if value not in (None, ""):
                    merged_filters[key] = value

        raw_rows = self._fetch_all_cycle_rows(today)
        filtered = qf.filter_rows(
            raw_rows,
            filters=merged_filters,
            period=period,
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )
        qf.sort_rows(
            filtered, merged_filters, _INVOICE_COL,
            default_sort="jatuh_tempo",
        )
        return filtered
    
    # ============================================================
    # PUBLIC API — LIST DUE 
    # ============================================================
    def list_due(
        self,
        mode: str = "outstanding",
        *,
        filters: dict[str, Any] | None = None,
        page: int = 1,
        page_size: int = MAX_DISPLAY,
    ) -> dict[str, Any]:
        mode_norm = str(mode or "outstanding").strip().lower()
        if mode_norm not in {"outstanding", "due_today", "due_soon"}:
            mode_norm = "outstanding"

        filtered = self._invoice_filtered_rows(mode_norm, filters)

        name_suffix = ""
        if filters and filters.get("nama_customer"):
            name_suffix = f" — {filters['nama_customer']}"

        labels = {
            "outstanding": ("OUTSTANDING INVOICE", "Belum Lunas"),
            "due_today":   ("INVOICE JATUH TEMPO", "Hari Ini"),
            "due_soon":    ("INVOICE JATUH TEMPO", f"{self.lookahead_days} Hari Ke Depan"),
        }
        heading, label = labels.get(mode_norm, labels["outstanding"])
        result = self._render_compact_list(
            filtered, heading + name_suffix, label,
            page=page, page_size=page_size,
        )
        result["compact_mode"] = mode_norm
        result["compact_filters"] = dict(filters or {})
        result["compact_heading"] = heading + name_suffix
        result["compact_period"] = label
        return result

    # ============================================================
    # PUBLIC API — CARI INVOICE
    # ============================================================
    def find_invoice(self, query: str) -> dict[str, Any]:
        target = str(query or "").strip()
        if not target:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Masukkan nomor invoice. Contoh: 'kamal 037'."
                ),
            }

        target_upper = target.upper()
        agen: str | None = None
        seq: int | None = None

        if target_upper.startswith("INV/"):
            parts = target_upper.split("/")
            if len(parts) == 3:
                agen = parts[1].strip()
                try:
                    seq = int(parts[2])
                except ValueError:
                    seq = None
        else:
            m = re.match(
                r"^([A-Z0-9 _.-]+?)[/ ](\d{1,4})$",
                target_upper,
            )
            if m:
                agen = m.group(1).strip()
                try:
                    seq = int(m.group(2))
                except ValueError:
                    seq = None

        if not agen or seq is None:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Format invoice tidak dikenali: {target}. "
                    "Contoh: 'kamal 037' atau 'INV/KAMAL/037'."
                ),
            }

        agen_norm = agen.replace("PAK ", "").strip()
        target_no_inv = f"INV/{agen_norm}/{seq:03d}"

        matches: list[dict[str, Any]] = []
        for sheet in self.service.list_sheets():
            for row in self.service.business_rows(sheet):
                no_inv = str(row.get("no_inv") or "").strip().upper()
                if no_inv == target_no_inv:
                    matches.append(row)

        if not matches:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    f"Invoice {target_no_inv} tidak ditemukan."
                ),
            }

        base_url = _resolve_base_url()
        lines = [
            f"🧾 *INVOICE {target_no_inv}*",
            SEPARATOR_LIGHT,
            "",
        ]
        for row in matches:
            lines.extend(self._render_row(row, base_url=base_url))
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    # ============================================================
    # PUBLIC API — OVERDUE REMINDER
    # ============================================================
    def overdue_reminder_text(self, today: date | None = None) -> str | None:
        today = today or date.today()
        overdue: list[tuple[dict[str, Any], date]] = []

        for sheet in self.service.list_sheets():
            for row in self.service.business_rows(sheet, today=today):
                if not row.get("outstanding"):
                    continue
                due = parse_date(
                    row.get("jatuh_tempo"), iso_search=True, serial=True,
                )
                if due and due < today:
                    overdue.append((row, due))

        if not overdue:
            return None

        overdue.sort(key=lambda pair: pair[1])

        lines = [
            "⚠️ *REMINDER INVOICE JATUH TEMPO*",
            f"{CAL} {today.strftime('%d-%m-%Y')}",
            SEPARATOR_LIGHT,
            "",
            f"*{len(overdue)} invoice* sudah melewati jatuh tempo:",
            "",
        ]
        for row, due in overdue:
            days = (today - due).days
            no_inv = str(row.get("no_inv") or "-")
            sub = str(row.get("sub_agen") or row.get("agen") or "-")
            outstanding = format_idr(row.get("outstanding"))
            lines.append(f"• {no_inv} ({sub})")
            lines.append(
                f"  Jatuh tempo: {due.strftime('%d-%m-%Y')} "
                f"({days} hari lewat)"
            )
            lines.append(f"  Outstanding: {outstanding}")
        lines.append(SEPARATOR_LIGHT)
        return "\n".join(lines)

    def overdue_reminder_response(self) -> dict[str, Any]:
        text = self.overdue_reminder_text()
        if text is None:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada invoice overdue saat ini."
                ),
            }

        try:
            from src.config.settings import settings
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "ERROR",
                "message": f"{ERR}Gagal memuat settings: {exc}",
            }

        recipient = str(
            getattr(settings, "finance_admin_phone", "628131228751") or "08131228751"
        ).strip()
        if not recipient:
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}`FINANCE_ADMIN_PHONE` belum dikonfigurasi. "
                    "Set variabel tersebut agar reminder dapat dikirim.\n\n"
                    f"*Pratinjau:*\n{text}"
                ),
            }

        try:
            from src.whatsapp.sender import WhatsAppSender
            from src.whatsapp.client import WhatsAppClient
            sender = WhatsAppSender(client=WhatsAppClient())
            sender.send(recipient, text)
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "ERROR",
                "message": f"{ERR}Gagal mengirim reminder: {exc}",
            }

        return {
            "status": "SUCCESS",
            "message": (
                f"✅ Reminder invoice dikirim ke admin finance "
                f"({recipient})."
            ),
        }

    def summary(self) -> dict[str, Any]:
        today = date.today()
        rows = self._fetch_all_cycle_rows(today)

        if not rows:
            lines = [
                "🧾 *RINGKASAN INVOICE*",
                f"{CAL} Snapshot: {today.strftime('%d-%m-%Y')}",
                SEPARATOR_LIGHT,
                "📭 Belum ada data invoice.",
                SEPARATOR_LIGHT,
            ]
            return {"status": "SUCCESS", "message": "\n".join(lines)}

        total_value = qf.aggregate_rows(rows, "total_invoice", op="sum")
        total_outstanding = sum(
            float(r.get("outstanding") or 0)
            for r in rows
            if float(r.get("outstanding") or 0) > 0
        )
        total_lunas = total_value - total_outstanding

        status_groups = qf.group_rows(rows, "status")
        status_summary: list[tuple[str, int, float]] = []
        for status, group_rows in status_groups.items():
            value = qf.aggregate_rows(group_rows, "total_invoice", op="sum")
            status_summary.append((status, len(group_rows), value))
        status_summary.sort(key=lambda x: -x[2])

        unpaid_rows = [
            r for r in rows if float(r.get("outstanding") or 0) > 0
        ]
        agent_groups = qf.group_rows(unpaid_rows, "sheet")
        agent_ranking: list[tuple[str, float, int]] = []
        for agen, group in agent_groups.items():
            agent_out = sum(
                float(r.get("outstanding") or 0) for r in group
            )
            if agent_out > 0:
                agent_ranking.append((agen, agent_out, len(group)))
        agent_ranking.sort(key=lambda x: -x[1])
        top_agents = agent_ranking[:3]

        lines: list[str] = [
            "🧾 *RINGKASAN INVOICE*",
            f"{CAL} Snapshot: {today.strftime('%d-%m-%Y')}",
            SEPARATOR_LIGHT,
            f"📊 Total Invoice       : {len(rows)}",
            f"💰 Total Nilai         : {self._format_idr_compact(total_value)}",
            f"📈 Total Outstanding   : {self._format_idr_compact(total_outstanding)}",
            f"✅ Total Lunas         : {self._format_idr_compact(total_lunas)}",
            SEPARATOR_LIGHT,
            "📝 Rincian Status:",
        ]
        for status, count, value in status_summary:
            emoji = self._status_emoji(status)
            lines.append(
                f"   • {emoji} {status:<15} : {count:>2} invoice · "
                f"{self._format_idr_compact(value)}"
            )
        lines.append(SEPARATOR_LIGHT)
        lines.append("📊 3 Agen dengan Outstanding Terbesar:")
        for i, (agen, out, count) in enumerate(top_agents, 1):
            lines.append(
                f"   {i}. *{agen}* · {self._format_idr_compact(out)} "
                f"({count} inv)"
            )
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    def due_summary(self, *, lookahead_days: int | None = None) -> dict[str, Any]:
        today = date.today()
        n = lookahead_days if lookahead_days is not None else self.lookahead_days
        cutoff = today + timedelta(days=n)

        raw_rows = self._fetch_all_cycle_rows(today)
        unpaid = qf.filter_rows(
            raw_rows,
            filters={"hanya_belum_lunas": True},
            period=qf.Period(None, None, "", ""),
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )

        overdue_rows: list[dict[str, Any]] = []
        today_rows: list[dict[str, Any]] = []
        upcoming_rows: list[dict[str, Any]] = []
        for r in unpaid:
            due = parse_date(r.get("jatuh_tempo"), iso_search=True, serial=True)
            if due is None:
                continue
            if due < today:
                overdue_rows.append(r)
            elif due == today:
                today_rows.append(r)
            elif due <= cutoff:
                upcoming_rows.append(r)

        all_due = overdue_rows + today_rows + upcoming_rows

        if not all_due:
            lines = [
                "🧾 *RINGKASAN INVOICE JATUH TEMPO*",
                f"{CAL} Snapshot: {today.strftime('%d-%m-%Y')}",
                SEPARATOR_LIGHT,
                "📭 Tidak ada invoice jatuh tempo.",
                SEPARATOR_LIGHT,
            ]
            return {"status": "SUCCESS", "message": "\n".join(lines)}

        def _sum_out(rows):
            return sum(float(r.get("outstanding") or 0) for r in rows)

        total_val = qf.aggregate_rows(all_due, "total_invoice", op="sum")
        overdue_val = _sum_out(overdue_rows)
        today_val = _sum_out(today_rows)
        upcoming_val = _sum_out(upcoming_rows)

        # Top 3 agen berdasarkan outstanding
        agent_groups = qf.group_rows(all_due, "sheet")
        agent_ranking: list[tuple[str, float, int]] = []
        for agen, group in agent_groups.items():
            out = sum(float(r.get("outstanding") or 0) for r in group)
            if out > 0:
                agent_ranking.append((agen, out, len(group)))
        agent_ranking.sort(key=lambda x: -x[1])
        top_agents = agent_ranking[:3]

        lines: list[str] = [
            "🧾 *RINGKASAN INVOICE JATUH TEMPO*",
            f"{CAL} Snapshot: {today.strftime('%d-%m-%Y')}",
            SEPARATOR_LIGHT,
            f"📊 Total Invoice     : {len(all_due)}",
            f"💰 Total Nilai       : {self._format_idr_compact(total_val)}",
            f"📈 Overdue           : {len(overdue_rows)} invoice · "
            f"{self._format_idr_compact(overdue_val)}",
            f"📅 Hari Ini          : {len(today_rows)} invoice · "
            f"{self._format_idr_compact(today_val)}",
            f"⏳ Akan Datang       : {len(upcoming_rows)} invoice · "
            f"{self._format_idr_compact(upcoming_val)}",
            SEPARATOR_LIGHT,
            "📊 Top 3 Agen:",
        ]
        for i, (agen, out, count) in enumerate(top_agents, 1):
            lines.append(
                f"   {i}. *{agen}* · {self._format_idr_compact(out)} "
                f"({count} inv)"
            )
        lines.append(SEPARATOR_LIGHT)
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # [07-R1] TOP INVOICES — invoice terbesar
    # ============================================================
    def top_invoices(self, limit: int = 10) -> dict[str, Any]:
        today = date.today()
        rows = self._fetch_all_cycle_rows(today)
        top = qf.top_n_rows(rows, "total_invoice", limit, reverse=True)

        def fmt(i: int, row: dict[str, Any]) -> str:
            sheet = str(row.get("sheet") or "-")
            total = self._format_idr_compact(row.get("total_invoice"))
            no_inv = str(row.get("no_inv") or "-")
            qty = self._format_qty_sum(row)
            status = str(row.get("status") or "-")
            emoji = self._status_emoji(status)
            return (
                f"{i}. *{sheet}* · {total} · {no_inv} · {qty} qty · "
                f"{emoji} {status}"
            )

        total_val = qf.aggregate_rows(top, "total_invoice", op="sum")
        footer = [
            f"📈 Total Top {len(top)}: {self._format_idr_compact(total_val)}",
        ]
        return self._render_simple_list(
            top, "INVOICE TERBESAR",
            f"Snapshot: {today.strftime('%d-%m-%Y')}",
            formatter=fmt, footer=footer,
        )

    # ============================================================
    # [07-R4] BY BATCH — invoice per batch_index
    # ============================================================
    def by_batch(self, batch_index: int) -> dict[str, Any]:
        today = date.today()
        try:
            idx = int(batch_index)
        except (TypeError, ValueError):
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "batch_index tidak valid. Contoh: 'invoice batch 1'."
                ),
            }

        raw_rows = self._fetch_all_cycle_rows(today)
        filtered = qf.filter_rows(
            raw_rows,
            filters={"batch_index": idx},
            period=qf.Period(None, None, f"Batch {idx}", ""),
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )
        qf.sort_rows(filtered, {}, _INVOICE_COL, default_sort="jatuh_tempo")

        total_val = qf.aggregate_rows(filtered, "total_invoice", op="sum")
        outstanding = sum(
            float(r.get("outstanding") or 0) for r in filtered
        )
        # [FIX-07-R4] header_extra '📊 Total: N invoice · Rp...'
        header_extra = [
            f"📊 Total: {len(filtered)} invoice · "
            f"{self._format_idr_compact(total_val)}",
        ]
        footer = [
            f"📈 Total Batch: {self._format_idr_compact(total_val)}",
            f"💰 Total Outstanding: {self._format_idr_compact(outstanding)}",
        ]

        def fmt(i: int, row: dict[str, Any]) -> str:
            no_inv = str(row.get("no_inv") or "-")
            total = self._format_total_invoice(row.get("total_invoice"))
            dt = self._format_date_dash(row.get("jatuh_tempo"))
            emoji = self._status_emoji(row.get("status"))
            status = str(row.get("status") or "-")
            return f"{i}. {no_inv} · {total} · {dt} · {emoji} {status}"

        return self._render_simple_list(
            filtered, "INVOICE PER BATCH",
            f"Batch {idx:03d} · Snapshot: {today.strftime('%d-%m-%Y')}",
            formatter=fmt, header_extra=header_extra, footer=footer,
        )

    # ============================================================
    # [07-R6] OVERDUE — sudah lewat jatuh tempo
    # ============================================================
    def overdue_only(self) -> dict[str, Any]:
        today = date.today()
        raw_rows = self._fetch_all_cycle_rows(today)
        period = qf.Period(
            date(2000, 1, 1),
            today - timedelta(days=1),
            "Sudah Lewat Jatuh Tempo",
            qf.PERIOD_DUE_DATE,
        )
        filtered = qf.filter_rows(
            raw_rows,
            filters={"hanya_belum_lunas": True},
            period=period,
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )
        qf.sort_rows(filtered, {}, _INVOICE_COL, default_sort="jatuh_tempo")

        def fmt(i: int, row: dict[str, Any]) -> str:
            no_inv = str(row.get("no_inv") or "-")
            total = self._format_total_invoice(row.get("total_invoice"))
            dt = self._format_date_dash(row.get("jatuh_tempo"))
            due = parse_date(
                row.get("jatuh_tempo"), iso_search=True, serial=True,
            )
            days = (today - due).days if due else 0
            return f"{i}. {no_inv} · {total} · {dt} · ({days} hari lewat)"

        total_val = sum(
            float(r.get("outstanding") or 0) for r in filtered
        )
        header_extra = [
            f"📊 Total: {len(filtered)} invoice · "
            f"{self._format_idr_compact(total_val)}",
        ]
        footer = [f"{WARN_PRE}Segera lakukan penagihan."]
        return self._render_simple_list(
            filtered, "INVOICE OVERDUE",
            f"Snapshot: {today.strftime('%d-%m-%Y')}",
            formatter=fmt, header_extra=header_extra, footer=footer,
        )

    # ============================================================
    # [07-R7] NO DUE DATE — invoice tanpa jatuh tempo
    # ============================================================
    def no_due_date(self) -> dict[str, Any]:
        today = date.today()
        raw_rows = self._fetch_all_cycle_rows(today)
        filtered = qf.filter_rows(
            raw_rows,
            filters={"tanpa_jatuh_tempo": True, "hanya_belum_lunas": True},
            period=qf.Period(None, None, "", ""),
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )

        def fmt(i: int, row: dict[str, Any]) -> str:
            no_inv = str(row.get("no_inv") or "-")
            total = self._format_total_invoice(row.get("total_invoice"))
            return f"{i}. {no_inv} · {total} · Belum Di Input Admin"

        total_val = qf.aggregate_rows(filtered, "total_invoice", op="sum")
        # [FIX-07-R7] Total ke header; footer hanya info.
        header_extra = [
            f"📊 Total: {len(filtered)} invoice · "
            f"{self._format_idr_compact(total_val)}",
        ]
        footer = [
            "ℹ️ Hubungi admin untuk melengkapi tanggal jatuh tempo.",
        ]
        return self._render_simple_list(
            filtered, "INVOICE TANPA JATUH TEMPO",
            f"Snapshot: {today.strftime('%d-%m-%Y')}",
            formatter=fmt, header_extra=header_extra, footer=footer,
        )

    # ============================================================
    # [07-R8] WITH NOTE — invoice dengan catatan
    # ============================================================
    def with_note(self) -> dict[str, Any]:
        today = date.today()
        raw_rows = self._fetch_all_cycle_rows(today)
        filtered = qf.filter_rows(
            raw_rows,
            filters={"has_note": True},
            period=qf.Period(None, None, "", ""),
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )

        def fmt(i: int, row: dict[str, Any]) -> str:
            no_inv = str(row.get("no_inv") or "-")
            total = self._format_total_invoice(row.get("total_invoice"))
            catatan = str(row.get("catatan") or "").strip()
            return (
                f"{i}. {no_inv} · {total}\n"
                f"   {PEN} Catatan: {catatan}"
            )

        header_extra = [f"📊 Total: {len(filtered)} invoice"]
        return self._render_simple_list(
            filtered, "INVOICE DENGAN CATATAN",
            f"Snapshot: {today.strftime('%d-%m-%Y')}",
            formatter=fmt, header_extra=header_extra,
            separator_between_rows=True,
            # close_separator=True (default)
        )

    # ============================================================
    # [07-R9] BY STATUS — invoice per status
    # ============================================================
    def by_status(self, status: str) -> dict[str, Any]:
        today = date.today()
        status_clean = str(status or "").strip().upper()
        raw_rows = self._fetch_all_cycle_rows(today)
        filtered = qf.filter_rows(
            raw_rows,
            filters={"status": status_clean},
            period=qf.Period(None, None, "", ""),
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )
        qf.sort_rows(filtered, {}, _INVOICE_COL, default_sort="jatuh_tempo")

        def fmt(i: int, row: dict[str, Any]) -> str:
            no_inv = str(row.get("no_inv") or "-")
            total = self._format_total_invoice(row.get("total_invoice"))
            sheet = str(row.get("sheet") or "-")
            dt = self._format_date_dash(row.get("jatuh_tempo"))
            return f"{i}. {no_inv} · {total} · {sheet} · {dt}"

        total_val = qf.aggregate_rows(filtered, "total_invoice", op="sum")
        header_extra = [
            f"📊 Total: {len(filtered)} invoice · "
            f"{self._format_idr_compact(total_val)}",
        ]
        return self._render_simple_list(
            filtered, f"INVOICE STATUS {status_clean}",
            f"Snapshot: {today.strftime('%d-%m-%Y')}",
            formatter=fmt, header_extra=header_extra,
            close_separator=True,
        )

    # ============================================================
    # [07-R12] OUTSTANDING PER AGEN — outstanding per agen
    # ============================================================
    def outstanding_by_agent(
        self,
        *,
        page: int = 1,
        page_size: int = MAX_DISPLAY,
    ) -> dict[str, Any]:
        today = date.today()
        raw_rows = self._fetch_all_cycle_rows(today)

        groups = qf.group_rows(raw_rows, "sheet")
        ranking: list[dict[str, Any]] = []
        negative_pool = 0.0
        for agen, group in groups.items():
            out_total = sum(float(r.get("outstanding") or 0) for r in group)
            if abs(out_total) <= 1.0:
                continue
            if out_total < 0:
                negative_pool += out_total
                continue
            overdue = sum(
                float(r.get("outstanding") or 0)
                for r in group
                if self._row_overdue(r, today)
            )
            ranking.append({
                "agen": agen, "outstanding": out_total,
                "overdue": overdue, "count": len(group),
            })
        ranking.sort(key=lambda x: -x["outstanding"])

        if not ranking and negative_pool == 0.0:
            return {"status": "SUCCESS",
                    "message": empty_state("Tidak ada outstanding invoice.")}

        total_out = sum(r["outstanding"] for r in ranking) + negative_pool
        total_overdue = sum(r["overdue"] for r in ranking)
        n_overdue = sum(1 for r in ranking if r["overdue"] > 0)

        try: page = max(int(page), 1)
        except (TypeError, ValueError): page = 1
        try: page_size = max(int(page_size), 1)
        except (TypeError, ValueError): page_size = MAX_DISPLAY
        total_pages = max((len(ranking) + page_size - 1) // page_size, 1)
        if page > total_pages: page = total_pages
        start_idx = (page - 1) * page_size
        end_idx = min(start_idx + page_size, len(ranking))
        shown = ranking[start_idx:end_idx]

        lines = [
            "🧾 *OUTSTANDING PER AGEN*",
            f"{CAL} Snapshot: {today.strftime('%d-%m-%Y')}",
            f"📊 Total: {len(ranking)} agen · {self._format_idr_compact(total_out)}",
            SEPARATOR_LIGHT, "",
        ]

        for i, item in enumerate(shown, start=start_idx + 1):
            lines.append(
                f"{i}. {item['agen']} · "
                f"{self._format_idr_compact(item['outstanding'])}"
            )

        lines.append("")
        if total_pages > 1:
            lines.append(f"📄 Halaman {page}/{total_pages} · Total {len(ranking)} agen")
            lines.append(f"Ketik nomor halaman (1-{total_pages}) untuk pindah")
        lines.append(SEPARATOR_LIGHT)
        lines.append(f"📈 Total Outstanding: {self._format_idr_compact(total_out)}")
        if negative_pool < -1.0:
            lines.append(
                f"ℹ️ Termasuk kredit agen: "
                f"{self._format_idr_compact(abs(negative_pool))}"
            )
        if n_overdue > 0:
            lines.append(f"⚠️ Overdue           : "
                        f"{self._format_idr_compact(total_overdue)}")
        lines.append(SEPARATOR_LIGHT)

        return {
            "status": "SUCCESS",
            "message": "\n".join(lines),
            "compact_pagination": {
                "page": page, "page_size": page_size,
                "total": len(ranking), "total_pages": total_pages,
                "start": start_idx + 1, "end": end_idx,
            },
            "compact_mode": "outstanding_by_agent",
        }

    @staticmethod
    def _row_overdue(row: dict[str, Any], today: date) -> bool:
        due = parse_date(
            row.get("jatuh_tempo"), iso_search=True, serial=True,
        )
        return bool(due and due < today and float(row.get("outstanding") or 0) > 0)

    # ============================================================
    # [07-R13] DUE THIS MONTH — jatuh tempo bulan ini
    # ============================================================
    def due_this_month(self, parameter: str | None = None) -> dict[str, Any]:
        today = date.today()
        param = parameter or today.strftime("%m-%Y")
        resolved = qf.resolve_period(param, "month", {})
        if resolved is None or resolved.start is None or resolved.end is None:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Format bulan tidak valid. Gunakan MM-YYYY."
                ),
            }

        period = qf.Period(
            resolved.start, resolved.end, resolved.label, qf.PERIOD_DUE_DATE,
        )
        raw_rows = self._fetch_all_cycle_rows(today)
        filtered = qf.filter_rows(
            raw_rows,
            filters={},
            period=period,
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )
        qf.sort_rows(filtered, {}, _INVOICE_COL, default_sort="jatuh_tempo")

        total_val = qf.aggregate_rows(filtered, "total_invoice", op="sum")
        outstanding = sum(
            float(r.get("outstanding") or 0) for r in filtered
        )
        header_extra = [
            f"📊 Total: {len(filtered)} invoice · "
            f"{self._format_idr_compact(total_val)}",
        ]
        footer = [
            f"📈 Total Nilai: {self._format_idr_compact(total_val)}",
            f"💰 Outstanding: {self._format_idr_compact(outstanding)}",
        ]
        return self._render_simple_list(
            filtered,
            "INVOICE JATUH TEMPO BULAN INI",
            resolved.label, header_extra=header_extra, footer=footer,
        )

    # ============================================================
    # [07-R14] PAID INVOICES — invoice sudah dibayar
    # ============================================================
    def paid_invoices(self) -> dict[str, Any]:
        today = date.today()
        raw_rows = self._fetch_all_cycle_rows(today)
        filtered = qf.filter_rows(
            raw_rows,
            filters={"max_outstanding": 0},
            period=qf.Period(None, None, "", ""),
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )
        qf.sort_rows(filtered, {}, _INVOICE_COL, default_sort="tanggal", )
        filtered.sort(
            key=lambda r: qf.parse_date(r.get("tanggal")) or date.min,
            reverse=True,
        )

        total_val = qf.aggregate_rows(filtered, "total_invoice", op="sum")
        header_extra = [
            f"📊 Total: {len(filtered)} invoice · "
            f"{self._format_idr_compact(total_val)}",
        ]
        footer = [
            f"📈 Total Dibayar: {self._format_idr_compact(total_val)}",
        ]
        return self._render_simple_list(
            filtered, "INVOICE SUDAH DIBAYAR",
            f"Snapshot: {today.strftime('%d-%m-%Y')}",
            header_extra=header_extra, footer=footer,
        )

    # ============================================================
    # [07-R15] UNPAID NO PAYMENT — belum ada pembayaran
    # ============================================================
    def unpaid_no_payment(self) -> dict[str, Any]:
        today = date.today()
        raw_rows = self._fetch_all_cycle_rows(today)
        filtered = qf.filter_rows(
            raw_rows,
            filters={
                "hanya_belum_lunas": True,
                "hanya_tanpa_pembayaran": True,
            },
            period=qf.Period(None, None, "", ""),
            col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )
        qf.sort_rows(filtered, {}, _INVOICE_COL, default_sort="jatuh_tempo")

        total_invoice_val = qf.aggregate_rows(
            filtered, "total_invoice", op="sum",
        )
        total_out = sum(
            float(r.get("outstanding") or 0) for r in filtered
        )
        header_extra = [
            f"📊 Total: {len(filtered)} invoice · "
            f"{self._format_idr_compact(total_invoice_val)}",
        ]
        footer = [
            f"📈 Total: {self._format_idr_compact(total_out)}",
        ]
        return self._render_simple_list(
            filtered, "INVOICE BELUM ADA PEMBAYARAN",
            f"Snapshot: {today.strftime('%d-%m-%Y')}",
            header_extra=header_extra, footer=footer,
        )

    # ============================================================
    # [07-R19] LATEST INVOICES — invoice terbaru
    # ============================================================
    def latest_invoices(self, limit: int = 5) -> dict[str, Any]:
        today = date.today()
        try:
            n = max(int(limit), 1)
        except (TypeError, ValueError):
            n = 5
        raw_rows = self._fetch_all_cycle_rows(today)
        # Sortir by tanggal desc
        sorted_rows = sorted(
            raw_rows,
            key=lambda r: qf.parse_date(r.get("tanggal")) or date.min,
            reverse=True,
        )
        top = sorted_rows[:n]

        def fmt(i: int, row: dict[str, Any]) -> str:
            no_inv = str(row.get("no_inv") or "-")
            total = self._format_total_invoice(row.get("total_invoice"))
            dt = self._format_date_dash(row.get("tanggal"))
            status = str(row.get("status") or "-")
            emoji = self._status_emoji(status)
            return f"{i}. {no_inv} · {total} · {dt} · {emoji} {status}"

        total_val = qf.aggregate_rows(top, "total_invoice", op="sum")
        footer = [
            f"📈 Total: {self._format_idr_compact(total_val)}",
        ]
        return self._render_simple_list(
            top, "INVOICE TERBARU",
            f"Snapshot: {today.strftime('%d-%m-%Y')}",
            formatter=fmt, footer=footer,
        )

    # ============================================================
    # [07-R20] COMPARE PERIODS — bulan ini vs bulan lalu
    # ============================================================
    def compare_periods(
        self,
        parameter: str | None = None,
    ) -> dict[str, Any]:
        today = date.today()

        this_month_str = today.strftime("%m-%Y")
        if today.month == 1:
            prev_month_date = date(today.year - 1, 12, 1)
        else:
            prev_month_date = date(today.year, today.month - 1, 1)
        last_month_str = prev_month_date.strftime("%m-%Y")

        this_resolved = qf.resolve_period(this_month_str, "month", {})
        last_resolved = qf.resolve_period(last_month_str, "month", {})

        if (
            this_resolved is None or last_resolved is None
            or this_resolved.start is None or last_resolved.start is None
        ):
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Gagal menentukan periode bulan ini/bulan lalu."
                ),
            }

        raw_rows = self._fetch_all_cycle_rows(today)

        this_period = qf.Period(
            this_resolved.start, this_resolved.end,
            this_resolved.label, qf.PERIOD_MONTH,
        )
        last_period = qf.Period(
            last_resolved.start, last_resolved.end,
            last_resolved.label, qf.PERIOD_MONTH,
        )
        this_rows = qf.filter_rows(
            raw_rows, filters={}, period=this_period, col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )
        last_rows = qf.filter_rows(
            raw_rows, filters={}, period=last_period, col=_INVOICE_COL,
            search_columns=_INVOICE_SEARCH_COLUMNS,
        )

        this_count = len(this_rows)
        last_count = len(last_rows)
        this_val = qf.aggregate_rows(this_rows, "total_invoice", op="sum")
        last_val = qf.aggregate_rows(last_rows, "total_invoice", op="sum")

        diff_count = this_count - last_count
        diff_val = this_val - last_val
        pct_count = (
            diff_count / last_count * 100.0 if last_count > 0 else 0.0
        )
        pct_val = diff_val / last_val * 100.0 if last_val > 0 else 0.0

        if diff_val > 0:
            status = "NAIK"
        elif diff_val < 0:
            status = "TURUN"
        else:
            status = "STABIL"

        def _signed(n: float) -> str:
            return "+" if n >= 0 else ""

        lines = [
            "🧾 *PERBANDINGAN INVOICE*",
            f"{CAL} {this_resolved.label} vs {last_resolved.label}",
            SEPARATOR_LIGHT,
            f"{this_resolved.label}   : {this_count} invoice · "
            f"{self._format_idr_compact(this_val)}",
            f"{last_resolved.label} : {last_count} invoice · "
            f"{self._format_idr_compact(last_val)}",
            SEPARATOR_LIGHT,
            f"📈 Selisih Invoice : {_signed(diff_count)}{diff_count} "
            f"({_signed(pct_count)}{pct_count:.1f}%)",
            f"💰 Selisih Nilai   : {_signed(diff_val)}"
            f"{self._format_idr_compact(abs(diff_val))} "
            f"({_signed(pct_val)}{pct_val:.1f}%)",
            f"📊 Status          : {status}",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    # ============================================================
    # CHAT ENTRY POINT — routing lengkap skenario 04 & 07
    # ============================================================
    def try_handle_chat(self, raw_text: str) -> dict[str, Any] | None:
        text = str(raw_text or "").strip()
        if not text:
            return None
        low = text.lower()

        if _CHAT_REMINDER_RE.search(low):
            result = self.overdue_reminder_response()
            result.setdefault("__perm__", "audit_log.create")
            return result

        if _CHAT_DUE_SUMMARY_RE.search(low):
            return self.due_summary()

        if _CHAT_SUMMARY_RE.search(low):
            return self.summary()

        if _CHAT_COMPARE_RE.search(low):
            return self.compare_periods()

        if _CHAT_OUTSTANDING_AGENT_RE.search(low):
            return self.outstanding_by_agent()

        if _CHAT_DUE_MONTH_RE.search(low):
            return self.due_this_month()

        if _CHAT_DUE_WEEK_RE.search(low):
            return self.due_soon(days=7)

        if _CHAT_DUE_DETAIL_RE.search(low):
            return self.due_window()

        m = _CHAT_TOP_RE.search(low)
        if m:
            try:
                limit = int(m.group(1) or m.group(2) or m.group(3) or 10)
            except (TypeError, ValueError):
                limit = 10
            return self.top_invoices(limit=max(1, min(limit, MAX_DISPLAY)))

        if _CHAT_OVERDUE_RE.search(low):
            return self.overdue_only()

        if _CHAT_NO_DUE_RE.search(low):
            return self.no_due_date()

        if _CHAT_WITH_NOTE_RE.search(low):
            return self.with_note()

        if _CHAT_UNPAID_NOPAY_RE.search(low):
            return self.unpaid_no_payment()

        if _CHAT_PAID_RE.search(low):
            return self.paid_invoices()

        m = _CHAT_BY_STATUS_RE.search(low)
        if m:
            return self.by_status(m.group(1).upper())

        m = _CHAT_BY_BATCH_RE.search(low)
        if m:
            try:
                idx = int(m.group(1))
            except (TypeError, ValueError):
                idx = 1
            return self.by_batch(batch_index=idx)

        m = _CHAT_LATEST_RE.search(low)
        if m:
            try:
                limit = int(m.group(1) or 5)
            except (TypeError, ValueError):
                limit = 5
            return self.latest_invoices(limit=max(1, min(limit, MAX_DISPLAY)))

        if "jatuh tempo" not in low:
            m = _CHAT_INV_SLASH_RE.search(text)
            if m:
                return self.find_invoice(f"{m.group(1)} {m.group(2)}")
            m = _CHAT_SPECIFIC_INVOICE_RE.search(low)
            if m:
                return self.find_invoice(f"{m.group(1)} {m.group(2)}")

        if "invoice" in low and "jatuh tempo" in low:
            return self.list_due("due_soon")

        return None

    # ============================================================
    # PUBLIC API LAMA
    # ============================================================
    def generate(
        self, parameter=None, parameter_type=None, *,
        sheet_name=None, sub_agent=None, filters=None,
    ):
        filters = dict(filters or {})
        ptype = str(parameter_type or "").strip().lower()
        due_marker = bool(filters.get("due"))

        if ptype == "invoice_custom_range":
            return self._render_custom_range(parameter, filters)

        if ptype in {"outstanding", "invoice_list_agent"}:
            due_filters: dict[str, Any] = {}
            for key in ("nama_customer", "customer", "q"):
                if filters.get(key) not in (None, ""):
                    due_filters[key] = filters[key]
            if (
                ptype == "invoice_list_agent"
                and parameter
                and "nama_customer" not in due_filters
                and "customer" not in due_filters
            ):
                due_filters["nama_customer"] = str(parameter).strip()
            return self.list_due("outstanding", filters=due_filters)

        if due_marker and ptype in ("", "today"):
            parameter_type = "due_today"
            parameter = None
        elif due_marker and ptype == "yesterday":
            parameter = (date.today() - timedelta(days=1)).strftime("%d-%m-%Y")
            parameter_type = "due_date"
        elif due_marker and ptype == "date" and parameter:
            parameter_type = "due_date"
        if due_marker and "due" not in filters:
            filters = {**filters, "due": True}

        extra = {
            k: v for k, v in filters.items()
            if k not in ("due", "q")
        }
        if (
            parameter_type == "due_today"
            and not sheet_name and not sub_agent and not extra
            and "q" not in filters
        ):
            base = self.due_today()
            if base.get("status") == "SUCCESS":
                return base

        rows = self._collect(
            parameter, parameter_type,
            sheet_name=sheet_name, sub_agent=sub_agent,
            filters=filters, only_unpaid=True, detail=False,
        )
        rows = [r for r in rows if self._is_unpaid(r)]

        result = qf.run_query(
            rows,
            parameter=parameter,
            parameter_type=parameter_type,
            filters=filters,
            col=_INVOICE_COL,
            due_marker=due_marker,
            search_columns=_INVOICE_SEARCH_COLUMNS,
            default_size=MAX_DISPLAY,
            max_size=MAX_DISPLAY,
            lookahead_days=self.lookahead_days,
        )

        period = (
            result.period.label
            or (str(parameter).strip() if parameter else "")
            or "Hari Ini"
        )

        if not result.page.rows:
            return {
                "status": "SUCCESS",
                "message": "\n".join([
                    "🧾 *LAPORAN INVOICE*",
                    f"{CAL} {period}",
                    SEPARATOR_LIGHT,
                    "",
                    empty_state(
                        "Tidak ada invoice belum lunas untuk filter "
                        "yang diminta."
                    ),
                ]),
            }

        lines = [
            "🧾 *LAPORAN INVOICE*",
            f"{CAL} {period}",
            SEPARATOR_LIGHT,
            "",
        ]
        base_url = _resolve_base_url()
        for idx, row in enumerate(result.page.rows):
            lines.extend(self._render_row(row, base_url=base_url))
            if idx < len(result.page.rows) - 1:
                lines.append("")
        if result.page.hidden > 0:
            lines.append(more_items(result.page.hidden, "invoice"))
            lines.append(SEPARATOR_LIGHT)
        lines.append(
            f"{PAGE} Halaman {result.page.page} · "
            f"{len(result.page.rows)} dari {result.page.total} invoice"
        )
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}

    def due_today(self):
        today = date.today()
        rows: list[dict[str, Any]] = []
        for sheet in self.service.list_sheets():
            for row in self.service.business_rows(sheet, today=today):
                due = parse_date(row.get("jatuh_tempo"), iso_search=True, serial=True)
                if due and due <= today and row.get("outstanding"):
                    rows.append(row)
        return self._render_grouped(rows, "INVOICE JATUH TEMPO", "Hari Ini")

    def due_soon(self, days: int | None = None):
        n = days if days is not None else self.lookahead_days
        today = date.today()
        cutoff = today + timedelta(days=n)
        rows: list[dict[str, Any]] = []
        for sheet in self.service.list_sheets():
            for row in self.service.business_rows(sheet, today=today):
                due = parse_date(row.get("jatuh_tempo"), iso_search=True, serial=True)
                if due and due <= cutoff and row.get("outstanding"):
                    rows.append(row)
        return self._render_grouped(rows, "INVOICE JATUH TEMPO", f"{n} Hari Ke Depan")

    def unpaid_list(self):
        rows: list[dict[str, Any]] = []
        for sheet in self.service.list_sheets():
            for row in self.service.business_rows(sheet):
                if self._is_unpaid(row):
                    rows.append(row)
        return self._render_grouped(rows, "INVOICE BELUM LUNAS", "Semua")


__all__ = ["InvoiceReport", "INVOICE_COLOR_MAP", "_COLOR_FILL_HEX"]