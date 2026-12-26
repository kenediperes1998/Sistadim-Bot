# /home/nitesane98/Documents/Sistadim-ERP/src/reports/pengiriman_report.py
"""Laporan pengiriman — sumber data PostgreSQL `operasional.pengiriman`.

[FIX-CENTRAL-QUERY-FILTER] Modul ini TIDAK memuat logika filter/pencarian.
Seluruh tanggung jawab periode, filter, dan pencarian didelegasikan ke
`src.services.query_filter` (single source of truth):

    - Periode          : `qf.resolve_period()`
    - Filter baris     : `qf.filter_rows()` (mobil/supir/produk/shift +
                         periode lewat `col.date`)
    - Sortir           : `qf.sort_rows()`
    - Paginasi         : `qf.paginate()`

Modul ini hanya bertanggung jawab atas:
    - I/O  : fetch dari `operasional.pengiriman` via SQLAlchemy.
    - Group: satu pickup = grup (sheet, mobil, supir_kenek).
    - Render: tampilan WhatsApp sesuai `02_laporan_pengiriman.txt`.
"""
from __future__ import annotations

from collections import OrderedDict
from typing import Any

from sqlalchemy import text

from src.database.connection import pg_engine
from src.services import query_filter as qf
from src.services.pengiriman_service import DeliveryService
from src.ui import (
    BOX, CAL, CHART, CLIP, CLOCK, CRYSTAL, MAX_ITEMS, SEPARATOR_LIGHT,
    TRUCK, USER, empty_state, field_line, format_qty, more_items,
    report_header,
)


# [FIX-CENTRAL-QUERY-FILTER] ColumnMap kanonik untuk pickup rows.
# `sheet=None` → `filter_rows` TIDAK memakai fallback nama-sheet saat
# memeriksa period; kolom `tanggal` (dari DB) menjadi otoritatif.
_COL = qf.ColumnMap(
    date="tanggal",
    sheet=None,
    sub_agent=None,
    agent=None,
    status=None,
    outstanding=None,
    total_invoice=None,
    payment=None,
    no_inv=None,
    customer=None,
    product="produk",
    vehicle="mobil",
    driver="supir_kenek",
    shift="shift",
)

# `q` filter untuk pickup rows: cari di mobil/supir/produk.
_SEARCH_COLUMNS: tuple[str, ...] = ("mobil", "supir_kenek", "produk")


class DeliveryReport:
    """Report pengiriman berbasis PostgreSQL `operasional.pengiriman`."""

    def __init__(self, service=None):
        # `service` dipertahankan untuk backward-compat; sumber data
        # aktual = tabel operasional.pengiriman via pg_engine.
        self.service = service or DeliveryService()

    # ============================================================
    # I/O — di luar cakupan filter
    # ============================================================
    def _list_sheets(self) -> list[str]:
        """Diagnostik/backward-compat: daftar sheet `<DD> S#` distinct.

        Tidak dipakai `generate()` — hanya utilitas.
        """
        with pg_engine.connect() as c:
            rows = c.execute(text("""
                SELECT DISTINCT sheet FROM (
                    SELECT COALESCE(
                               _source_sheet,
                               TO_CHAR(tanggal,'DD') || ' ' || shift
                           ) AS sheet
                      FROM operasional.pengiriman
                     WHERE tanggal IS NOT NULL
                       AND shift IS NOT NULL
                ) t
                WHERE sheet IS NOT NULL AND sheet <> ''
                ORDER BY sheet
            """)).fetchall()
        return [str(r[0]) for r in rows]

    def _fetch_pickups(self) -> list[dict]:
        """Fetch SEMUA pickup dari PostgreSQL, tanpa filter.

        Satu query. Grouping = (sheet, mobil, supir_kenek) → quantities.
        Filter periode & atribut dilakukan OLEH `qf.filter_rows`.
        """
        with pg_engine.connect() as c:
            rows = c.execute(text("""
                SELECT COALESCE(_source_sheet,
                                TO_CHAR(tanggal,'DD') || ' ' || shift) AS sheet,
                       tanggal,
                       shift,
                       mobil,
                       supir_kenek,
                       nama_produk,
                       qty
                  FROM operasional.pengiriman
                 WHERE tanggal IS NOT NULL
                   AND shift IS NOT NULL
                 ORDER BY tanggal, sheet, mobil, supir_kenek, nama_produk
            """)).fetchall()

        groups: "OrderedDict[tuple, dict]" = OrderedDict()
        for r in rows:
            key = (r[0], str(r[3] or ""), str(r[4] or ""))
            if key not in groups:
                groups[key] = {
                    "sheet":        r[0],
                    "tanggal":      r[1],
                    "shift":        r[2],
                    "mobil":        str(r[3] or ""),
                    "supir_kenek":  str(r[4] or ""),
                    "quantities":   {},
                }
            groups[key]["quantities"][str(r[5] or "")] = float(r[6] or 0)

        pickups: list[dict] = []
        for g in groups.values():
            g["produk"] = ", ".join(g["quantities"].keys())
            pickups.append(g)
        return pickups

    def _read_sheet(self, sheet: str) -> dict:
        """Backward-compat utility: baca satu sheet tanpa filter tanggal.

        Dipertahankan untuk skrip diagnostik lama. `generate()` TIDAK
        memakai method ini — `generate()` memakai `_fetch_pickups()`
        + `qf.filter_rows()`.
        """
        with pg_engine.connect() as c:
            rows = c.execute(text("""
                SELECT tanggal, shift, mobil, supir_kenek, nama_produk, qty
                  FROM operasional.pengiriman
                 WHERE COALESCE(_source_sheet,
                                TO_CHAR(tanggal,'DD') || ' ' || shift) = :s
                 ORDER BY mobil, supir_kenek, nama_produk
            """), {"s": sheet}).fetchall()

        if not rows:
            return {"sheet": sheet, "tanggal": None, "shift": None,
                    "rows": []}

        groups: "OrderedDict[tuple, dict]" = OrderedDict()
        for r in rows:
            key = (str(r[2] or ""), str(r[3] or ""))
            if key not in groups:
                groups[key] = {
                    "mobil": key[0],
                    "supir": key[1],
                    "quantities": {},
                }
            groups[key]["quantities"][str(r[4] or "")] = float(r[5] or 0)

        return {
            "sheet":   sheet,
            "tanggal": rows[0][0],
            "shift":   rows[0][1],
            "rows":    list(groups.values()),
        }

    # ============================================================
    # Render helpers (bukan filter/search)
    # ============================================================
    @staticmethod
    def _shift_label(sheet: str) -> str:
        parts = str(sheet or "").split(" ", 1)
        shift = parts[1] if len(parts) == 2 else "-"
        if shift[:1].upper() == "S" and len(shift) > 1:
            shift = shift[1:]
        return shift

    @staticmethod
    def _fmt_date(value) -> str:
        if hasattr(value, "strftime"):
            return value.strftime("%d-%m-%Y")
        return str(value or "").strip() or "-"

    # ============================================================
    # MAIN
    # ============================================================
    def generate(self, parameter=None, parameter_type=None, *, filters=None):
        filters = dict(filters or {})

        # [FIX-CENTRAL-QUERY-FILTER] Default "hari ini" bila tak ada tipe.
        effective_type = str(parameter_type or "").strip() or qf.PERIOD_TODAY
        period = qf.resolve_period(parameter, effective_type, filters)

        # I/O: ambil semua pickup (tanpa filter).
        pickups = self._fetch_pickups()

        # Filter: SATU-SATUNYA pintu — `qf.filter_rows`.
        pickups = qf.filter_rows(
            pickups,
            filters=filters,
            period=period,
            col=_COL,
            search_columns=_SEARCH_COLUMNS,
        )

        if not pickups:
            return {
                "status": "SUCCESS",
                "message": empty_state(
                    "Tidak ada data pengiriman untuk periode yang diminta."
                ),
            }

        # Sortir: `qf.sort_rows` (default tanggal asc — stabil).
        qf.sort_rows(pickups, filters, _COL, default_sort="tanggal")

        # Paginasi: `qf.paginate` (page = 1, size = MAX_ITEMS).
        page = qf.paginate(
            pickups, filters,
            default_size=MAX_ITEMS, max_size=MAX_ITEMS,
        )

        # Render
        lines = [report_header(
            BOX, "LAPORAN PENGIRIMAN", f"{CAL} {period.label}"
        )]
        lines.append(f"{CHART} Total Pickup: {page.total}")
        lines.append("")

        for idx, pickup in enumerate(page.rows, 1):
            quantities = pickup.get("quantities") or {}
            total_qty = sum(float(v or 0) for v in quantities.values())
            shift_label = self._shift_label(pickup.get("sheet") or "")

            lines.append(f"{CLIP} *PENGIRIMAN #{idx}*")
            lines.append(field_line(
                CAL, "Tanggal",
                self._fmt_date(pickup.get("tanggal")), width=11,
            ))
            lines.append(field_line(
                CLOCK, "Shift", f"Shift {shift_label}", width=11,
            ))
            lines.append(field_line(
                TRUCK, "Mobil",
                pickup.get("mobil") or "-", width=11,
            ))
            lines.append(field_line(
                USER, "Supir",
                pickup.get("supir_kenek") or "-", width=11,
            ))
            for product_name, qty in quantities.items():
                lines.append(field_line(
                    CRYSTAL, str(product_name),
                    f"{format_qty(qty)} qty", width=11,
                ))
            lines.append(field_line(
                CHART, "Kuantitas",
                f"{format_qty(total_qty)} qty", width=11,
            ))
            lines.append(SEPARATOR_LIGHT)
            if idx < len(page.rows):
                lines.append("")

        if page.hidden > 0:
            lines.append(more_items(page.hidden, "pickup"))
            lines.append(SEPARATOR_LIGHT)

        return {"status": "SUCCESS", "message": "\n".join(lines)}


PengirimanReport = DeliveryReport

__all__ = ["DeliveryReport", "PengirimanReport"]