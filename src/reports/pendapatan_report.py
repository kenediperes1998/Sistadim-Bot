# /home/nitesane98/Documents/Sistadim-ERP/src/reports/pendapatan_report.py
"""Laporan piutang berbasis PIUTANG BERJALAN dari ledger Spreadsheet B.

[FIX C-05] Modul aktual adalah `pendapatan_service`.
[REFACTOR-QUERY-FILTER-CENTRALIZATION]
    Helper yang sebelumnya diduplikasi di file ini dipindahkan ke
    `src.services.query_filter`:

      - `_parse_day_range` (module-level) → `qf.parse_day_range`
      - `_norm`                           → `qf.norm`
      - `_to_number`                      → `qf.to_number`
      - `_resolve_period`                 → dibungkus dari `qf.resolve_period`
      - `_search_sheets`                  → dibungkus dari `qf.search_sheets`
      - `_paginate`                       → dibungkus dari `qf.paginate`

    `parameter_type="range"` di-handle lokal dengan pre-validasi bulan
    sebelum `qf.parse_day_range` (qf men-drop bulan invalid secara
    silent).

    Logika report-specific (`_filter_rows`, `_sort_rows`, `_render_*`)
    TETAP di file ini.
"""
from __future__ import annotations

import calendar
from datetime import date

from src.services.pendapatan_service import ReceivableService
from src.reports.invoice_report import InvoiceReport
from src.services.invoice_service import InvoiceService
from src.services import query_filter as qf
from src.ui import (
    CAL, CHART, CLIP, INFO, MAX_ITEMS, MONEY, PAGE, PEN, RECEIPT,
    SEPARATOR_LIGHT,
    empty_state, field_line, format_date, format_idr, format_qty,
    more_items, parse_date, report_header,
)


class PenerimaanReport:
    """Laporan piutang berbasis PIUTANG BERJALAN dari ledger Spreadsheet B."""

    DISPLAY_LIMIT = MAX_ITEMS
    MAX_PAGE_SIZE = 100
    FIELD_WIDTH = 16

    def __init__(self, service=None, invoice_report=None):
        self.service = service or ReceivableService()
        self._invoice_report = invoice_report or InvoiceReport(
            service=InvoiceService()
        )

    # ============================================================
    # HELPERS — thin wrappers → query_filter
    # ============================================================
    @staticmethod
    def _norm(value) -> str:
        return qf.norm(value)

    @staticmethod
    def _to_number(value):
        return qf.to_number(value)

    # ============================================================
    # PERIODE — dibungkus dari query_filter.resolve_period
    # ============================================================
    @classmethod
    def _resolve_period(cls, parameter, parameter_type, filters):
        filters = dict(filters or {})
        ptype = str(parameter_type or "").strip().lower()

        if ptype == "range":
            _raw = str(parameter or "").strip()
            if "|" in _raw:
                _month_raw = _raw.split("|", 1)[1].strip()
                if _month_raw:
                    try:
                        _mm_s, _, _yyyy_s = _month_raw.partition("-")
                        _mm_i = int(_mm_s)
                        _yyyy_i = int(_yyyy_s)
                        if not (1 <= _mm_i <= 12) or not (1900 <= _yyyy_i <= 9999):
                            return None, None, None
                    except (ValueError, TypeError, AttributeError):
                        return None, None, None

            parsed = qf.parse_day_range(parameter)
            if parsed is None:
                return None, None, None
            start_d, end_d, month_spec = parsed
            today = date.today()
            if month_spec:
                mm_s, yyyy_s = month_spec.split("-")
                yyyy_i = int(yyyy_s)
                mm_i = int(mm_s)
                label = (
                    f"Tanggal {start_d} s.d. {end_d} "
                    f"({mm_s.zfill(2)}-{yyyy_s})"
                )
            else:
                yyyy_i, mm_i = today.year, today.month
                label = f"Tanggal {start_d} s.d. {end_d}"
            last_day = calendar.monthrange(yyyy_i, mm_i)[1]
            if end_d > last_day:
                end_d = last_day
            return (
                date(yyyy_i, mm_i, start_d),
                date(yyyy_i, mm_i, end_d),
                label,
            )

        period = qf.resolve_period(parameter, parameter_type, filters)
        if period.start is None and period.end is None:
            return None, None, None
        return period.start, period.end, period.label

    # ============================================================
    # SEARCH (nama sheet / agen) — wrapper qf.search_sheets
    # ============================================================
    @staticmethod
    def _search_sheets(sheets: list[str], filters: dict) -> list[str]:
        return qf.search_sheets(
            sheets, filters or {},
            extra_keys=(
                "q", "nama_customer", "customer", "nama_agen",
                "agen", "sheet",
            ),
        )

    # ============================================================
    # FILTER (report-specific)
    # ============================================================
    @classmethod
    def _filter_rows(cls, rows, filters, period_start, period_end):
        out = rows

        sub = cls._norm(filters.get("sub_agent"))
        if sub:
            out = [r for r in out if sub in cls._norm(r.get("sub_agent"))]

        status = cls._norm(
            filters.get("status") or filters.get("status_piutang")
        )
        if status == "lunas":
            out = [r for r in out if float(r.get("piutang_berjalan") or 0) == 0]
        elif status in {"semua", "all"}:
            pass
        else:
            out = [r for r in out if float(r.get("piutang_berjalan") or 0) > 0]

        min_p = cls._to_number(filters.get("min_piutang"))
        if min_p is not None:
            out = [r for r in out if float(r.get("piutang_berjalan") or 0) >= min_p]
        max_p = cls._to_number(filters.get("max_piutang"))
        if max_p is not None:
            out = [r for r in out if float(r.get("piutang_berjalan") or 0) <= max_p]

        if period_start and period_end:
            filtered = []
            for r in out:
                d = parse_date(
                    r.get("last_transaction_date"),
                    iso_search=True, serial=True,
                )
                if d and period_start <= d <= period_end:
                    filtered.append(r)
            out = filtered

        return out

    # ============================================================
    # SORTIR (report-specific)
    # ============================================================
    @classmethod
    def _sort_rows(cls, rows, filters):
        sort_by = cls._norm(filters.get("sort_by") or "piutang")
        sort_dir = cls._norm(filters.get("sort_dir") or "desc")
        reverse = sort_dir != "asc"

        if sort_by in {"sheet", "agen", "nama", "name"}:
            rows.sort(key=lambda r: cls._norm(r.get("sheet")), reverse=reverse)
        elif sort_by in {"invoice", "invoice_count", "trx"}:
            rows.sort(key=lambda r: int(r.get("invoice_count") or 0), reverse=reverse)
        elif sort_by in {"tanggal", "date", "due", "jatuh_tempo"}:
            rows.sort(
                key=lambda r: parse_date(
                    r.get("last_transaction_date"),
                    iso_search=True, serial=True,
                ) or date.min,
                reverse=reverse,
            )
        else:
            rows.sort(
                key=lambda r: float(r.get("piutang_berjalan") or 0),
                reverse=reverse,
            )
        return rows

    # ============================================================
    # PAGINATION — wrapper qf.paginate
    # ============================================================
    @classmethod
    def _paginate(cls, rows, filters):
        page = qf.paginate(
            rows,
            filters or {},
            default_size=cls.DISPLAY_LIMIT,
            max_size=cls.MAX_PAGE_SIZE,
        )
        return page.rows, page.page, page.size, page.total

    # ============================================================
    # RENDER HELPERS
    # ============================================================
    @classmethod
    def _render_filters(cls, filters, period_label):
        bits = []
        q = (
            filters.get("q") or filters.get("nama_customer")
            or filters.get("customer") or filters.get("agen")
            or filters.get("sheet")
        )
        if q:
            bits.append(f"Agen: {q}")
        if filters.get("sub_agent"):
            bits.append(f"Sub: {filters['sub_agent']}")
        if filters.get("status"):
            bits.append(f"Status: {filters['status']}")
        if filters.get("min_piutang"):
            bits.append(f"Min: {filters['min_piutang']}")
        if filters.get("max_piutang"):
            bits.append(f"Maks: {filters['max_piutang']}")
        if period_label:
            bits.append(f"Periode: {period_label}")
        if not bits:
            return ""
        return "🔎 " + " | ".join(bits)

    # ------------------------------------------------------------------
    # [STATUS] Klasifikasi status per sheet
    # ------------------------------------------------------------------
    @staticmethod
    def _resolve_status(row: dict) -> str:
        from src.services import invoice_status_service as _iss

        outstanding = float(row.get("outstanding") or 0.0)

        if outstanding < -_iss.AMOUNT_TOLERANCE:
            return "LEBIH BAYAR"
        if outstanding <= _iss.AMOUNT_TOLERANCE:
            return "LUNAS"

        due = parse_date(row.get("due_date"), iso_search=True, serial=True)
        if due is None:
            return "BELUM LUNAS"

        today = date.today()
        if today < due:
            return "LANCAR"

        delta = (today - due).days
        if delta < _iss.JATUH_TEMPO_WINDOW_DAYS:
            return "JATUH TEMPO"
        return "PERINGATAN (3+ HARI)"

    @staticmethod
    def _resolve_catatan(row: dict) -> str:
        catatan = str(row.get("due_date") or "").strip()
        return catatan or "Belum Di Input Admin"

    # ============================================================
    # RENDER
    # ============================================================
    def generate(self, parameter=None, parameter_type=None, *, filters=None):
        filters = dict(filters or {})
        if parameter_type == "name" and parameter and not filters.get("nama_customer"):
            filters["nama_customer"] = str(parameter).strip()

        period_start, period_end, period_label = self._resolve_period(
            parameter, parameter_type, filters
        )

        sheets = self.service.list_sheets()
        sheets = self._search_sheets(sheets, filters)

        rows = []
        sub_agent = filters.get("sub_agent")
        for s in sheets:
            rows.append(self.service.summary(s, sub_agent=sub_agent))

        rows = self._filter_rows(rows, filters, period_start, period_end)

        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data piutang berjalan untuk filter yang diminta."
                ),
            }

        self._sort_rows(rows, filters)
        page_rows, page, size, total = self._paginate(rows, filters)

        period = period_label or parameter or "Semua"
        lines = [report_header(MONEY, "LAPORAN PIUTANG", f"{CAL} {period}")]

        filter_line = self._render_filters(filters, period_label)
        if filter_line:
            lines += [filter_line, ""]

        total_piutang = 0.0
        for index, r in enumerate(page_rows):
            piutang = float(r.get("piutang_berjalan") or 0)
            total_piutang += piutang
            lines += [
                f"{CLIP} *{r.get('sheet') or '-'}*",
                field_line(
                    RECEIPT, "Invoice",
                    format_qty(r.get("invoice_count")),
                    width=self.FIELD_WIDTH,
                ),
                field_line(
                    CHART, "Piutang Berjalan",
                    format_idr(piutang),
                    width=self.FIELD_WIDTH,
                ),
            ]
            if r.get("sub_agent"):
                lines.append(
                    field_line(
                        CLIP, "Sub Agen",
                        r.get("sub_agent"),
                        width=self.FIELD_WIDTH,
                    )
                )
            lines.append(
                field_line(
                    INFO, "Status",
                    self._resolve_status(r),
                    width=self.FIELD_WIDTH,
                )
            )
            lines.append(
                field_line(
                    PEN, "Catatan",
                    self._resolve_catatan(r),
                    width=self.FIELD_WIDTH,
                )
            )
            if r.get("last_transaction_date"):
                lines.append(
                    field_line(
                        CAL, "Transaksi Terakhir",
                        format_date(r.get("last_transaction_date")),
                        width=self.FIELD_WIDTH,
                    )
                )
            lines.append(SEPARATOR_LIGHT)
            if index < len(page_rows) - 1:
                lines.append("")

        hidden = total - ((page - 1) * size + len(page_rows))
        if hidden > 0:
            lines.append(more_items(hidden, "sheet"))
            lines.append(SEPARATOR_LIGHT)

        lines += [
            f"{CHART} Total Piutang Berjalan: {format_idr(total_piutang)}",
            f"{PAGE} Halaman {page} · {len(page_rows)} dari {total} sheet",
            SEPARATOR_LIGHT,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    def unpaid_list(self):
        return self.generate(filters={"status": "BELUM LUNAS"})

    def due_today(self):
        result = self._invoice_report.due_today()
        return result if result.get("status") == "SUCCESS" else {
            "status": "SUCCESS",
            "message": empty_state(
                "Tidak ada data piutang/penerimaan jatuh tempo."
            ),
        }


# === [POINT A.5] Alias: penerimaan → pendapatan ===
PendapatanReport = PenerimaanReport
ReceivableReport = PenerimaanReport

__all__ = ["PenerimaanReport", "PendapatanReport", "ReceivableReport"]