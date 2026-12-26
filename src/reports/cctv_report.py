"""Laporan validasi CCTV — perbandingan qty pengiriman vs qty CCTV.

Sumber data: schema `operasional.cctv` via gateway C.

[REFACTOR-SERVICES-REPORTS] Seluruh logika filter dipindahkan ke
`src.services.query_filter` (single source of truth):

    - `qf.filter_by_shift`   → filter shift (kolom ATAU _source_sheet)
    - `qf.filter_rows`       → mobil, supir, produk, status,
                               _source_sheet-based period
    - `qf.resolve_period`    → periode (today/yesterday/date/range/day)
    - `qf.sort_rows`         → sort sederhana via ColumnMap
    - `qf.paginate`          → tidak dipakai (truncation per sheet)

Perilaku render dipertahankan 100% (header, blok per sheet,
truncation `MAX_ITEMS` sheet, penanda status).
"""
from __future__ import annotations

from collections import defaultdict

from src.database.connection import get_database_client as get_client
from src.services import query_filter as qf
from src.ui import (
    BULLET, CAL, CCTV, CHART, CHECK, CLIP, CROSS, MAX_ITEMS, PAGE,
    SEPARATOR_LIGHT, TRUCK, USER, WARN_PRE,
    empty_state, format_qty, more_items, report_header,
)


# ============================================================
# ColumnMap untuk cctv — `tanggal` tidak ada, period via _source_sheet
# ============================================================
_COL = qf.ColumnMap(
    date=None,
    due=None,
    sheet="_source_sheet",
    sub_agent=None,
    agent=None,
    status="status",
    outstanding=None,
    total_invoice=None,
    payment=None,
    no_inv=None,
    customer=None,
    product="nama_produk",
    vehicle="mobil",
    driver="supir_kenek",
    shift=None,          # ditangani qf.filter_by_shift
    selisih="selisih",
)


class CCTVReport:
    """Laporan CCTV — operasional.cctv."""

    DISPLAY_LIMIT = MAX_ITEMS
    MAX_PAGE_SIZE = 100

    def __init__(self, client=None):
        self.client = client or get_client()

    # ============================================================
    # I/O — di luar cakupan filter
    # ============================================================
    def _rows(self) -> list[dict]:
        return list(self.client.request(
            "READ", "cctv", source="C", worksheet="cctv"
        ) or [])

    # ============================================================
    # Helpers render-only (bukan filter)
    # ============================================================
    @staticmethod
    def _sheet_of(row: dict) -> str:
        return str(row.get("_source_sheet") or "-").strip() or "-"

    @staticmethod
    def _shift_label(sheet: str) -> str:
        parts = str(sheet or "").split(" ", 1)
        shift = parts[1] if len(parts) == 2 else "-"
        if shift[:1].upper() == "S" and len(shift) > 1:
            shift = shift[1:]
        return shift

    @classmethod
    def _status_marker(cls, status: str) -> str:
        value = str(status or "").strip().upper()
        if value == "OK":
            return CHECK
        if value == "SELISIH":
            return CROSS
        return WARN_PRE

    @classmethod
    def _render_sheet_block(
        cls, sheet: str, sheet_rows: list[dict],
    ) -> list[str]:
        lines = [
            f"{CLIP} *{sheet} · Shift {cls._shift_label(sheet)}*",
            f"{CHART} Baris CCTV : {len(sheet_rows)}",
        ]
        for r in sheet_rows:
            mobil = str(r.get("mobil") or "-").strip() or "-"
            supir = str(r.get("supir_kenek") or "-").strip() or "-"
            produk = str(r.get("nama_produk") or "-").strip() or "-"
            qp = format_qty(r.get("qty_pengiriman"))
            qc = format_qty(r.get("qty_cctv"))
            status = str(r.get("status") or "").strip()
            marker = cls._status_marker(status)
            lines.append(f"{BULLET} {TRUCK} {mobil} · {USER} {supir}")
            lines.append(f"  {CCTV} {produk} · Kirim {qp} · CCTV {qc}")
            lines.append(
                f"  {marker} {status or '-'} · Selisih "
                f"{format_qty(r.get('selisih'))}"
            )
            catatan = str(r.get("catatan") or "").strip()
            if catatan:
                lines.append(f"  {CLIP} Catatan : {catatan}")
        lines.append(SEPARATOR_LIGHT)
        return lines

    # ============================================================
    # PUBLIC
    # ============================================================
    def generate(
        self, parameter=None, parameter_type=None, *, filters=None,
    ):
        filters = dict(filters or {})
        period = qf.resolve_period(parameter, parameter_type, filters)

        rows = self._rows()
        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data CCTV untuk periode yang diminta."
                ),
            }

        # 1. Pre-filter shift (report-specific: tidak ada kolom shift,
        #    hanya _source_sheet). Terpusat via qf.filter_by_shift.
        rows = qf.filter_by_shift(
            rows,
            filters.get("shift"),
            shift_column=None,
            sheet_column="_source_sheet",
        )

        # 2. Main filter (mobil/supir/produk/status/period) via qf.
        rows = qf.filter_rows(
            rows,
            filters=filters,
            period=period,
            col=_COL,
            search_columns=(),
        )

        if not rows:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data CCTV untuk filter yang diminta."
                ),
            }

        # 3. Sort via qf.sort_rows (default sheet ASC).
        qf.sort_rows(rows, filters, _COL, default_sort="sheet")

        # 4. Group per sheet + truncation per sheet (perilaku lama).
        grouped: dict[str, list[dict]] = defaultdict(list)
        sheet_order: list[str] = []
        for r in rows:
            sheet = self._sheet_of(r)
            if sheet not in grouped:
                sheet_order.append(sheet)
            grouped[sheet].append(r)

        period_label = period.label or parameter or "Semua"
        lines = [report_header(
            CCTV, "LAPORAN CCTV", f"{CAL} {period_label}"
        )]

        shown = sheet_order[:self.DISPLAY_LIMIT]
        for idx, sheet in enumerate(shown):
            lines.extend(self._render_sheet_block(sheet, grouped[sheet]))
            if idx < len(shown) - 1:
                lines.append("")

        if len(sheet_order) > self.DISPLAY_LIMIT:
            lines.append(more_items(
                len(sheet_order) - self.DISPLAY_LIMIT, "sheet"
            ))
            lines.append(SEPARATOR_LIGHT)

        lines.append(
            f"{PAGE} {len(rows)} baris · {len(sheet_order)} sheet"
        )
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}


__all__ = ["CCTVReport"]