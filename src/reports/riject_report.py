"""Laporan riject (pengembalian es) dari operasional.riject.

Sumber data: schema `operasional.riject` via gateway C.
Field: tanggal, shift, mobil, supir_kenek, keterangan, rit, jam,
       nama_produk, jumlah, catatan, _source_sheet.

[REFACTOR-SERVICES-REPORTS] Seluruh logika filter dipindahkan ke
`src.services.query_filter`:

    - `qf.filter_by_shift`   → shift (kolom `shift` ATAU `_source_sheet`)
    - `qf.filter_rows`       → mobil, supir, produk, keterangan, period
                               (period via `tanggal`)
    - `qf.resolve_period`    → periode
    - `qf.sort_rows`         → sort sederhana via ColumnMap
"""
from __future__ import annotations

from collections import defaultdict

from src.database.connection import get_database_client as get_client
from src.services import query_filter as qf
from src.ui import (
    BOX, BULLET, CAL, CHART, CLIP, CLOCK, MAX_ITEMS, PAGE,
    SEPARATOR_LIGHT, TRUCK, USER,
    empty_state, format_qty, more_items, report_header,
)


# ============================================================
# ColumnMap untuk riject — `tanggal` tersedia langsung
# ============================================================
_COL = qf.ColumnMap(
    date="tanggal",
    due=None,
    sheet="_source_sheet",
    sub_agent=None,
    agent=None,
    status=None,
    outstanding=None,
    total_invoice=None,
    payment=None,
    no_inv=None,
    customer=None,
    product="nama_produk",
    vehicle="mobil",
    driver="supir_kenek",
    shift="shift",
    keterangan="keterangan",
)


class RijectReport:
    """Laporan riject — operasional.riject."""

    DISPLAY_LIMIT = MAX_ITEMS
    MAX_PAGE_SIZE = 100

    def __init__(self, client=None):
        self.client = client or get_client()

    # ============================================================
    # I/O
    # ============================================================
    def _rows(self) -> list[dict]:
        return list(self.client.request(
            "READ", "riject", source="C", worksheet="riject"
        ) or [])

    # ============================================================
    # Helpers render-only
    # ============================================================
    @staticmethod
    def _sheet_of(row: dict) -> str:
        sheet = str(row.get("_source_sheet") or "").strip()
        if sheet:
            return sheet
        t = str(row.get("tanggal") or "").strip()
        s = str(row.get("shift") or "").strip()
        return f"{t} {s}".strip() or "-"

    @staticmethod
    def _shift_label(sheet: str) -> str:
        parts = str(sheet or "").split(" ", 1)
        shift = parts[1] if len(parts) == 2 else "-"
        if shift[:1].upper() == "S" and len(shift) > 1:
            shift = shift[1:]
        return shift

    @classmethod
    def _render_sheet_block(
        cls, sheet: str, sheet_rows: list[dict],
    ) -> list[str]:
        lines = [
            f"{CLIP} *{sheet} · Shift {cls._shift_label(sheet)}*",
            f"{CHART} Riject : {len(sheet_rows)} baris",
        ]

        by_mobil: dict[str, list[dict]] = defaultdict(list)
        order: list[str] = []
        for r in sheet_rows:
            mobil = str(r.get("mobil") or "-").strip() or "-"
            if mobil not in by_mobil:
                order.append(mobil)
            by_mobil[mobil].append(r)

        for mobil in order:
            rows = by_mobil[mobil]
            supir = str(rows[0].get("supir_kenek") or "-").strip() or "-"
            lines.append(f"{BULLET} {TRUCK} {mobil} · {USER} {supir}")

            for r in rows:
                keterangan = str(r.get("keterangan") or "-").strip() or "-"
                rit = r.get("rit")
                jam = r.get("jam")
                produk = str(r.get("nama_produk") or "-").strip() or "-"
                qty = format_qty(r.get("jumlah"))
                meta_bits = []
                if rit not in (None, ""):
                    meta_bits.append(f"Rit {rit}")
                if jam not in (None, ""):
                    meta_bits.append(f"Jam {jam}")
                meta = " · ".join(meta_bits)
                head = f"  {BOX} {produk} : {qty}"
                if meta:
                    head += f"  ({meta})"
                lines.append(head)
                lines.append(f"  {CLOCK} Keterangan : {keterangan}")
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
                    "Tidak ada data riject untuk periode yang diminta."
                ),
            }

        # 1. Pre-filter shift via qf.filter_by_shift (kolom `shift`
        #    prioritas, fallback ke `_source_sheet`).
        shift_val = filters.pop("shift", None)
        if shift_val not in (None, ""):
            rows = qf.filter_by_shift(
                rows,
                shift_val,
                shift_column="shift",
                sheet_column="_source_sheet",
            )

        # 2. Main filter (mobil/supir/produk/keterangan/period) via qf.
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
                    "Tidak ada data riject untuk filter yang diminta."
                ),
            }

        # 3. Sort via qf.sort_rows.
        qf.sort_rows(rows, filters, _COL, default_sort="sheet")

        # 4. Group per sheet + truncation per sheet.
        grouped: dict[str, list[dict]] = defaultdict(list)
        sheet_order: list[str] = []
        for r in rows:
            sheet = self._sheet_of(r)
            if sheet not in grouped:
                sheet_order.append(sheet)
            grouped[sheet].append(r)

        period_label = period.label or parameter or "Semua"
        lines = [report_header(
            BOX, "LAPORAN RIJECT", f"{CAL} {period_label}"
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


__all__ = ["RijectReport"]