# /home/nitesane98/Documents/Sistadim-ERP/src/reports/laporan_duedate.py
"""Laporan Invoice Jatuh Tempo — format kompak (no_inv + jatuh_tempo).

Format kanonik WAJIB (lihat `04_laporan_jatuh_tempo.txt`):

    <no>. <DD/MM/YYYY>, INV/<AGEN>/<kode>, Rp. xxx.xxx
    <no>. INV/<AGEN>/<kode>, Rp. xxx.xxx     ← baris tanpa jatuh_tempo

Contoh:
    1. 17/08/2026, INV/AHO/010, Rp. 132.000
    2. 22/09/2026, INV/KAMAL/037, Rp. 1.500.000

[REFACTOR-QUERY-FILTER] Sentralisasi filter/sortir/periode ke
`src.services.query_filter`:

    - qf.filter_rows          → filter outstanding + period (due_aware)
    - qf.sort_rows            → sortir default by `jatuh_tempo`
    - qf.resolve_period       → resolve bulan (`bulan_ini`)
    - qf.to_number            → parsing total invoice
    - qf.parse_date           → normalisasi tanggal

[04-SCENARIOS] Mode yang didukung `generate(parameter, parameter_type)`:

    parameter_type               parameter          Deskripsi
    ─────────────────────────────────────────────────────────────────
    "outstanding" (default)      -                  S2 semua belum lunas
    "due_today"                  -                  S3 due ≤ hari ini
                                                      (termasuk overdue)
    "due_soon"                   -                  S1/S4 due ≤ today+N
                                                      (default 30)
    "overdue"                    -                  S6 due < hari ini
    "bulan_ini" / "month"        "MM-YYYY" | None   S5 due dalam bulan
    "tanpa_jatuh_tempo"          -                  S11 due kosong

[04-S12] `summary()` mendelegasikan agregasi ke
`InvoiceReport.due_summary()` — satu sumber kebenaran agregasi
(status/outstanding/top-3-agen). Import lokal mencegah circular
`invoice_report ⇄ laporan_duedate`.

[FIX-EMPTY-HEADER] State kosong pada `_render_compact_list` WAJIB
menyertakan header 2 baris sesuai 04 Skenario 10:

    🧾 *INVOICE JATUH TEMPO*
    📅 30 Hari Ke Depan
    📭 Tidak ada invoice untuk filter yang diminta.

[FIX-S11-TRAILING] Skenario 11 `tanpa_jatuh_tempo` menambahkan
baris info setelah daftar:
    ℹ️ Hubungi admin untuk melengkapi tanggal jatuh tempo.

[CONSTRAINT] Field `warna`, `diskon`, `sales` TIDAK tersedia di
`_build_cycle_row` (`InvoiceService`) → method terkait TIDAK
diimplementasikan di sini (bukan asumsi).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from src.services.invoice_service import InvoiceService
from src.services import query_filter as qf
from src.ui import (
    CAL, MAX_ITEMS, empty_state, more_items, parse_date,
)

MAX_DISPLAY = MAX_ITEMS
DEFAULT_LOOKAHEAD_DAYS = 30
_HEADER_EMOJI = "🧾"

# Nama bulan Indonesia untuk label header `bulan_ini` (scenario 5).
_MONTH_NAMES_ID: tuple[str, ...] = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)

# ColumnMap kanonik untuk `qf.filter_rows` / `qf.sort_rows`.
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

_SEARCH_COLUMNS: tuple[str, ...] = (
    "sheet", "sub_agen", "agen", "no_inv", "nama_customer",
)

# Batas bawah periode untuk mode `due_aware` (S3/S4/S6).
# Nilai ini jauh sebelum data historis manapun sehingga
# `period.start <= due` selalu True untuk mode "termasuk overdue".
_MIN_DATE = date(2000, 1, 1)


class DueDateReport:
    """Laporan invoice jatuh tempo — format kompak (04)."""

    DISPLAY_LIMIT = MAX_DISPLAY

    def __init__(
        self,
        service: InvoiceService | None = None,
        lookahead_days: int = DEFAULT_LOOKAHEAD_DAYS,
    ):
        self.service = service or InvoiceService()
        self.lookahead_days = max(int(lookahead_days or 0), 0)

    # ============================================================
    # FORMAT HELPERS — kanonik 04
    # ============================================================
    @staticmethod
    def _format_due(value: Any) -> str:
        """Format `jatuh_tempo` → `DD/MM/YYYY` (kanonik 04)."""
        parsed = parse_date(value, iso_search=True, serial=True)
        if parsed is not None:
            return parsed.strftime("%d/%m/%Y")
        return str(value or "").strip() or "-"

    @staticmethod
    def _format_total(value: Any) -> str:
        """Format `total_invoice` → `Rp. xxx.xxx` (prefix `Rp. `)."""
        n = qf.to_number(value)
        if n is None:
            return "Rp. 0"
        try:
            return f"Rp. {int(round(n)):,}".replace(",", ".")
        except (TypeError, ValueError, OverflowError):
            return "Rp. 0"

    @classmethod
    def _header_lines(cls, heading: str, period_label: str) -> list[str]:
        """Header 2 baris kanonik 04 — tanpa blank line / separator."""
        return [
            f"{_HEADER_EMOJI} *{heading}*",
            f"{CAL} {period_label}",
        ]

    @classmethod
    def _bulan_ini_label(cls, period: qf.Period) -> str:
        """Label `bulan_ini` — `Bulan Ini (<Bulan> <Tahun>)` (S5)."""
        if period.start is None:
            return period.label or "Bulan Ini"
        try:
            month_name = _MONTH_NAMES_ID[period.start.month - 1]
        except (IndexError, AttributeError):
            return period.label or "Bulan Ini"
        return f"Bulan Ini ({month_name} {period.start.year})"

    # ============================================================
    # RENDERER COMPACT LIST
    # ============================================================
    @classmethod
    def _render_compact_list(
        cls,
        rows: list[dict[str, Any]],
        heading: str,
        period_label: str = "Hari Ini",
        *,
        trailing_lines: list[str] | None = None,
    ) -> dict[str, Any]:
        """Render format kompak 04.

        `trailing_lines`: baris tambahan SETELAH daftar (mis. S11
        `ℹ️ Hubungi admin ...`). Hanya ditambahkan jika ada baris.
        """
        if not rows:
            lines = cls._header_lines(heading, period_label)
            lines.append(
                empty_state(
                    "Tidak ada invoice untuk filter yang diminta."
                )
            )
            return {"status": "SUCCESS", "message": "\n".join(lines)}

        lines = cls._header_lines(heading, period_label)
        shown = rows[:MAX_DISPLAY]
        for i, row in enumerate(shown, start=1):
            no_inv = str(row.get("no_inv") or "-").strip()
            total_str = cls._format_total(row.get("total_invoice"))
            jt_raw = row.get("jatuh_tempo")
            if jt_raw and str(jt_raw).strip():
                jt_str = cls._format_due(jt_raw)
                lines.append(f"{i}. {jt_str}, {no_inv}, {total_str}")
            else:
                # Baris tanpa jatuh_tempo → tanpa tanggal / tanpa kurung.
                lines.append(f"{i}. {no_inv}, {total_str}")
        if len(rows) > MAX_DISPLAY:
            lines.append(
                more_items(len(rows) - MAX_DISPLAY, "invoice lain")
            )
        if trailing_lines:
            lines.extend(trailing_lines)
        return {
            "status": "SUCCESS",
            "message": "\n".join(lines).rstrip(),
        }

    # ============================================================
    # DATA COLLECTION — sentralisasi via query_filter
    # ============================================================
    def _fetch_all_rows(self, today: date) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for sheet in self.service.list_sheets():
            try:
                out.extend(self.service.business_rows(sheet, today=today))
            except Exception:
                continue
        return out

    @staticmethod
    def _resolve_month(parameter: Any, today: date) -> qf.Period | None:
        """Resolve `bulan_ini` → Period `PERIOD_DUE_DATE` (due_aware).

        Parameter:
          - None / "" / "bulan ini" / "this month" → bulan berjalan
          - "MM-YYYY" → bulan tersebut (via qf.resolve_period)
        Return None bila resolusi gagal sepenuhnya.
        """
        spec = str(parameter or "").strip()
        if not spec or spec.lower() in {"bulan ini", "this month"}:
            spec = today.strftime("%m-%Y")

        resolved = qf.resolve_period(spec, qf.PERIOD_MONTH, {})
        if resolved is None or not resolved.is_bounded:
            # Fallback: bulan berjalan.
            spec = today.strftime("%m-%Y")
            resolved = qf.resolve_period(spec, qf.PERIOD_MONTH, {})
            if resolved is None or not resolved.is_bounded:
                return None

        # Override kind → `_row_in_period` memakai `col.due` (jatuh_tempo),
        # bukan `col.date` (tanggal transaksi).
        return qf.Period(
            resolved.start, resolved.end,
            resolved.label, qf.PERIOD_DUE_DATE,
        )

    def _build_period(
        self, mode: str, *, today: date, parameter: Any = None,
    ) -> qf.Period:
        n = max(int(self.lookahead_days), 0)

        if mode == "due_soon":
            return qf.Period(
                _MIN_DATE, today + timedelta(days=n),
                f"{n} Hari Ke Depan", qf.PERIOD_DUE_SOON,
            )
        if mode == "due_today":
            # S3: termasuk overdue → start = _MIN_DATE.
            return qf.Period(
                _MIN_DATE, today, "Hari Ini", qf.PERIOD_DUE_DATE,
            )
        if mode == "overdue":
            return qf.Period(
                _MIN_DATE, today - timedelta(days=1),
                "Sudah Lewat Jatuh Tempo", qf.PERIOD_DUE_DATE,
            )
        if mode == "bulan_ini":
            resolved = self._resolve_month(parameter, today)
            if resolved is not None:
                return resolved
            # Fallback absolut: bulan berjalan via kalkulasi langsung.
            first = today.replace(day=1)
            next_month = (
                date(today.year + 1, 1, 1)
                if today.month == 12
                else date(today.year, today.month + 1, 1)
            )
            last = next_month - timedelta(days=1)
            return qf.Period(
                first, last,
                f"Bulan Ini ({today.strftime('%m-%Y')})",
                qf.PERIOD_DUE_DATE,
            )
        return qf.Period(None, None, "Belum Lunas", "")

    def _collect(
        self,
        mode: str,
        *,
        parameter: Any = None,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        filters = dict(filters or {})
        filters["hanya_belum_lunas"] = True

        today = date.today()
        period = self._build_period(mode, today=today, parameter=parameter)
        raw_rows = self._fetch_all_rows(today)

        filtered = qf.filter_rows(
            raw_rows,
            filters=filters,
            period=period,
            col=_INVOICE_COL,
            search_columns=_SEARCH_COLUMNS,
        )
        qf.sort_rows(
            filtered, filters, _INVOICE_COL, default_sort="jatuh_tempo",
        )
        return filtered

    def _collect_tanpa_jatuh_tempo(
        self, filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        filters = dict(filters or {})
        filters["hanya_belum_lunas"] = True
        filters["tanpa_jatuh_tempo"] = True

        today = date.today()
        period = qf.Period(None, None, "Belum Di Input Admin", "")
        raw_rows = self._fetch_all_rows(today)
        filtered = qf.filter_rows(
            raw_rows,
            filters=filters,
            period=period,
            col=_INVOICE_COL,
            search_columns=_SEARCH_COLUMNS,
        )
        qf.sort_rows(
            filtered, filters, _INVOICE_COL, default_sort="tanggal",
        )
        return filtered

    # ============================================================
    # PUBLIC — generate()
    # ============================================================
    def generate(
        self,
        parameter: Any = None,
        parameter_type: Any = None,
        *,
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        filters = dict(filters or {})
        mode = str(parameter_type or "outstanding").strip().lower()

        # -------------------- tanpa_jatuh_tempo (S11) --------------------
        if mode in {"tanpa_jatuh_tempo", "no_due_date", "without_due"}:
            rows = self._collect_tanpa_jatuh_tempo(filters)
            trailing = None
            if rows:
                trailing = [
                    "ℹ️ Hubungi admin untuk melengkapi tanggal jatuh tempo."
                ]
            return self._render_compact_list(
                rows,
                "INVOICE TANPA JATUH TEMPO",
                "Belum Di Input Admin",
                trailing_lines=trailing,
            )

        # -------------------- bulan_ini (S5) --------------------
        if mode in {"bulan_ini", "month", "this_month"}:
            filters_in = dict(filters)
            filters_in["hanya_belum_lunas"] = True
            today = date.today()
            period = self._build_period(
                "bulan_ini", today=today, parameter=parameter,
            )
            raw_rows = self._fetch_all_rows(today)
            filtered = qf.filter_rows(
                raw_rows,
                filters=filters_in,
                period=period,
                col=_INVOICE_COL,
                search_columns=_SEARCH_COLUMNS,
            )
            qf.sort_rows(
                filtered, filters_in, _INVOICE_COL,
                default_sort="jatuh_tempo",
            )
            return self._render_compact_list(
                filtered,
                "INVOICE JATUH TEMPO",
                self._bulan_ini_label(period),
            )

        # -------------------- mode due_aware standar --------------------
        if mode not in {"outstanding", "due_today", "due_soon", "overdue"}:
            mode = "outstanding"

        rows = self._collect(mode, filters=filters)

        labels = {
            "due_soon": (
                "INVOICE JATUH TEMPO",
                f"{self.lookahead_days} Hari Ke Depan",
            ),
            "due_today": ("INVOICE JATUH TEMPO", "Hari Ini"),
            "overdue": ("INVOICE OVERDUE", "Sudah Lewat Jatuh Tempo"),
            "outstanding": ("OUTSTANDING INVOICE", "Belum Lunas"),
        }
        heading, label = labels[mode]
        return self._render_compact_list(rows, heading, label)

    # ============================================================
    # PUBLIC — shortcuts
    # ============================================================
    def list_due(self, mode: str = "outstanding") -> dict[str, Any]:
        return self.generate(parameter_type=mode)

    def outstanding(self) -> dict[str, Any]:
        return self.generate(parameter_type="outstanding")

    def due_today(self) -> dict[str, Any]:
        return self.generate(parameter_type="due_today")

    def due_soon(self, days: int | None = None) -> dict[str, Any]:
        if days is not None:
            self.lookahead_days = max(int(days), 0)
        return self.generate(parameter_type="due_soon")

    def overdue(self) -> dict[str, Any]:
        return self.generate(parameter_type="overdue")

    def without_due_date(self) -> dict[str, Any]:
        return self.generate(parameter_type="tanpa_jatuh_tempo")

    def this_month(self, parameter: str | None = None) -> dict[str, Any]:
        return self.generate(
            parameter=parameter, parameter_type="bulan_ini",
        )

    # ============================================================
    # [04-S12] SUMMARY — delegasi ke InvoiceReport.due_summary
    # ============================================================
    def summary(self, *, lookahead_days: int | None = None) -> dict[str, Any]:
        """04 Skenario 12 — ringkasan invoice jatuh tempo.

        Delegasi ke `InvoiceReport.due_summary()` (sumber tunggal
        agregasi status/outstanding/top-agen). Import lokal mencegah
        circular `invoice_report ⇄ laporan_duedate`.
        """
        from src.reports.invoice_report import InvoiceReport
        n = (
            int(lookahead_days)
            if lookahead_days is not None
            else self.lookahead_days
        )
        return InvoiceReport(service=self.service).due_summary(
            lookahead_days=n,
        )


LaporanDueDate = DueDateReport

__all__ = ["DueDateReport", "LaporanDueDate"]