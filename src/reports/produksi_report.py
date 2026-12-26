# /home/nitesane98/Documents/Sistadim-ERP/src/reports/produksi_report.py
"""[REFACTOR-QUERY-FILTER-CENTRALIZATION]
    Modul-level `_parse_day_range` dihapus; seluruh pemanggil
    menggunakan `qf.parse_day_range` (sentralisasi parser rentang
    tanggal).

[FIX-RANGE-MONTH-VALIDATION] `qf.parse_day_range` men-drop bulan
    invalid secara SILENT (mengembalikan `month_spec=None`), bukan
    `None` untuk seluruh tuple. Untuk mempertahankan perilaku lama
    (bulan invalid → INFO), parameter `range` divalidasi di sini
    SEBELUM memanggil `qf.parse_day_range`.

[REVISI ESTETIKA — 2026-10] Format produksi disesuaikan dengan
    `Master Data/format Respon UI/01_laporan_produksi.txt`:
      - Header periode memakai garis DOBEL (20 karakter '━').
      - Label shift: '🕐 *SHIFT <n>*' (sheet name DIHAPUS).
      - Nama produk bold '*<nama>*' (bukan bullet).
      - Field indent 3 spasi (bukan 2).
      - Antar produk dipisah garis putus halus '┈' × 16.
      - Footer total memakai garis DOBEL; Rekap bold per produk.
      - Empty state menyertakan header lengkap + garis dobel.
"""
from __future__ import annotations

import calendar
import re
from datetime import datetime, timedelta
from typing import Any

from src.services.produksi_service import ProductionService
from src.services import query_filter as qf
from src.ui import (
    BOX,
    BULLET,
    CAL,
    CHART,
    FACTORY,
    TREND,
    TRUCK,
    empty_state,
    format_qty,
)


# Emoji tambahan khusus laporan produksi (diserut/susut/pecah).
# Didefinisikan lokal agar tidak mengubah src/ui/emojis.py.
_EMOJI_TREND_DOWN = "📉"

# [REVISI ESTETIKA] Konstanta visual — didefinisikan lokal agar
# tidak mengubah src/ui/emojis.py atau src/ui/mobile.py.
_SEPARATOR_PRODUCT = "┈" * 16
_SEPARATOR_DOUBLE = "━" * 20
_SHIFT_EMOJI = "🕐"

# Lebar anchor label (konsisten dengan format contoh user).
_PRODUCTION_LINE_WIDTH = 13
_INDENT = "   "


def _pl(emoji: str, label: str, value) -> str:
    """Baris produksi: 3 spasi indent + emoji + label + ' : ' + value."""
    label = str(label or "")
    col = max(_PRODUCTION_LINE_WIDTH, len(label) + 1)
    return f"{_INDENT}{emoji} {label:<{col}}: {value}"


def _format_stok_akhir(stok_akhir) -> str:
    """Format stok akhir -> '306 KG' / '306' / multi."""
    if not stok_akhir:
        return "-"
    parts = []
    for key, value in stok_akhir.items():
        unit = str(key or "").strip()
        unit_clean = re.sub(r"^\d+\s*", "", unit).strip()
        if unit_clean:
            parts.append(f"{format_qty(value)} {unit_clean}")
        else:
            parts.append(format_qty(value))
    return " | ".join(parts) if parts else "-"


def _shift_number(sheet_name: str) -> str:
    """Ekstrak nomor shift dari nama sheet 'DD S#'."""
    parts = str(sheet_name or "").split(" ", 1)
    if len(parts) != 2:
        return "-"
    shift = parts[1].strip()
    if shift[:1].upper() == "S" and len(shift) > 1:
        shift = shift[1:]
    return shift


class ProductionReport:
    """Report produksi berbasis blok stok Spreadsheet C."""

    FIELD_WIDTH = _PRODUCTION_LINE_WIDTH

    def __init__(self, service=None):
        self.service = service or ProductionService()

    @staticmethod
    def _day_selected(sheets, day: str):
        day = str(day).strip().zfill(2)
        return [
            s for s in sheets
            if str(s).strip().startswith(day + " S") or str(s).strip() == day
        ]

    @staticmethod
    def _parse_day(value: Any):
        raw = str(value or "").strip()
        if not raw:
            return None
        if raw.isdigit() and 1 <= int(raw) <= 31:
            return str(int(raw)).zfill(2)
        for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(raw, fmt).strftime("%d")
            except ValueError:
                continue
        digits = "".join(c for c in raw if c.isdigit())
        if len(digits) == 8:
            try:
                return datetime.strptime(digits, "%Y%m%d").strftime("%d")
            except ValueError:
                return None
        return None

    @staticmethod
    def _fmt_num(value) -> str:
        return format_qty(value)

    @staticmethod
    def _norm(value) -> str:
        return qf.norm(value)

    @staticmethod
    def _nonzero(value) -> bool:
        if value in (None, "", "-", "0", "0.0"):
            return False
        try:
            return float(str(value).replace(",", ".")) != 0
        except (TypeError, ValueError):
            return bool(str(value).strip())

    @classmethod
    def _has_data(cls, product: dict) -> bool:
        if cls._nonzero(product.get("stok_awal")):
            return True
        if cls._nonzero(product.get("total_produksi")):
            return True
        if cls._nonzero(product.get("pengambilan_mobil")):
            return True
        for key in ("diserut", "susut", "pecah"):
            if cls._nonzero(product.get(key)):
                return True
        for value in (product.get("mesin") or {}).values():
            if cls._nonzero(value):
                return True
        for value in (product.get("stok_akhir") or {}).values():
            if cls._nonzero(value):
                return True
        return False

    def _apply_filters(self, products, filters):
        if not filters:
            return products
        produk = self._norm(filters.get('produk') or filters.get('nama_product'))
        mesin = self._norm(filters.get('mesin'))
        out = []
        for product in products:
            if produk and produk not in self._norm(product.get("keterangan")):
                continue
            if mesin:
                mesin_names = {
                    self._norm(k) for k in (product.get("mesin") or {}).keys()
                }
                if mesin not in mesin_names:
                    continue
            out.append(product)
        return out

    @staticmethod
    def _product_lines(product: dict) -> list[str]:
        """Baris-baris produk sesuai format kanonik produksi."""
        name = product.get("keterangan") or "Tanpa keterangan"
        mesin = product.get("mesin") or {}

        lines = [f"*{name}*"]
        lines.append(_pl(BOX, "Stok awal", format_qty(product.get("stok_awal"))))
        for mesin_name, value in mesin.items():
            lines.append(_pl(FACTORY, str(mesin_name), format_qty(value)))
        lines.append(_pl(CHART, "Total mesin", format_qty(product.get("total_produksi"))))
        lines.append(_pl(TRUCK, "Ambil mobil", format_qty(product.get("pengambilan_mobil"))))
        lines.append(_pl(_EMOJI_TREND_DOWN, "Diserut", format_qty(product.get("diserut"))))
        lines.append(_pl(_EMOJI_TREND_DOWN, "Susut", format_qty(product.get("susut"))))
        lines.append(_pl(_EMOJI_TREND_DOWN, "Pecah", format_qty(product.get("pecah"))))
        lines.append(_pl(BOX, "Stok akhir", _format_stok_akhir(product.get("stok_akhir"))))
        return lines

    def _resolve_selection(self, sheets, parameter, parameter_type):
        """Return (selected_sheets, period_label) on success.
           Return (None, (status, message)) on validation error."""
        if parameter_type in {"yesterday", "yesterday_product", "yesterday_shift"}:
            day = (datetime.now() - timedelta(days=1)).strftime("%d")
            return self._day_selected(sheets, day), "Kemarin"

        if parameter_type == "day":
            day = self._parse_day(parameter)
            if day is None:
                return None, (
                    'INFO',
                    '📌 Format tanggal tidak dikenali. '
                    'Gunakan DD/MM/YYYY atau YYYY-MM-DD.',
                )
            return self._day_selected(sheets, day), f"Tanggal {day}"

        if parameter_type == "last_days":
            try:
                days = max(int(parameter), 1)
            except (TypeError, ValueError):
                days = 30
            today = datetime.now()
            target_days = {
                (today - timedelta(days=i)).strftime("%d")
                for i in range(days)
            }
            selected = [
                s for s in sheets
                if str(s).strip().split(" ", 1)[0].zfill(2) in target_days
            ]
            return selected, f"{days} Hari Terakhir"

        if parameter_type == "range":
            _raw_param = str(parameter or "").strip()
            if "|" in _raw_param:
                _month_raw = _raw_param.split("|", 1)[1].strip()
                if _month_raw:
                    try:
                        _mm_s, _, _yyyy_s = _month_raw.partition("-")
                        _mm_i = int(_mm_s)
                        _yyyy_i = int(_yyyy_s)
                        if not (1 <= _mm_i <= 12) or not (1900 <= _yyyy_i <= 9999):
                            raise ValueError
                    except (ValueError, TypeError, AttributeError):
                        return None, (
                            'INFO',
                            '📌 Format bulan pada rentang tidak valid.',
                        )

            parsed = qf.parse_day_range(_raw_param)
            # [FIX-RANGE-NATURAL] Fallback ke natural format
            # "DD-MM-YYYY s/d DD-MM-YYYY" (reference 01-S6). Konversi ke
            # triple (start_day, end_day, month_spec) agar sisa fungsi
            # (di bawah) tetap dipakai tanpa duplikasi.
            if parsed is None:
                _dr = qf.parse_date_range(_raw_param)
                if _dr:
                    _s, _e = _dr
                    if _s.year == _e.year and _s.month == _e.month:
                        parsed = (
                            _s.day,
                            _e.day,
                            f"{_s.month:02d}-{_s.year:04d}",
                        )
                    else:
                        # Range lintas bulan: gunakan day-based best-effort
                        # (tidak ada semantic "month" tunggal).
                        parsed = (_s.day, _e.day, None)
            if parsed is None:
                return None, (
                    'INFO',
                    '📌 Rentang tanggal tidak valid. Gunakan format '
                    '"tanggal 1 sampai dengan tanggal 31" '
                    'atau "DD-MM-YYYY s/d DD-MM-YYYY".',
                )

            start_d, end_d, month_spec = parsed
            if month_spec:
                try:
                    mm_s, yyyy_s = month_spec.split("-")
                    mm_i, yyyy_i = int(mm_s), int(yyyy_s)
                    if not (1 <= mm_i <= 12):
                        raise ValueError
                except (ValueError, AttributeError):
                    return None, (
                        'INFO',
                        '📌 Format bulan pada rentang tidak valid.',
                    )
                period_label = (
                    f"Tanggal {start_d} s.d. {end_d} "
                    f"({mm_s.zfill(2)}-{yyyy_s})"
                )
            else:
                now = datetime.now()
                yyyy_i, mm_i = now.year, now.month
                period_label = f"Tanggal {start_d} s.d. {end_d}"
            last_day = calendar.monthrange(yyyy_i, mm_i)[1]
            if end_d > last_day:
                end_d = last_day
            target_days = {str(d).zfill(2) for d in range(start_d, end_d + 1)}
            selected = [
                s for s in sheets
                if str(s).strip().split(" ", 1)[0].zfill(2) in target_days
            ]
            return selected, period_label

        if parameter_type == "date":
            day = self._parse_day(parameter)
            if day is None:
                return None, (
                    'INFO',
                    '📌 Format tanggal tidak dikenali. '
                    'Gunakan DD/MM/YYYY atau YYYY-MM-DD.',
                )
            return self._day_selected(sheets, day), parameter

        if not parameter or parameter_type in {"today", "today_product", "today_shift"}:
            day = datetime.now().strftime("%d")
            return self._day_selected(sheets, day), "Hari Ini"

        selected = [s for s in sheets if str(parameter).strip() in s]
        return selected, (parameter or "Hari Ini")

    def generate(self, parameter=None, parameter_type=None, *, filters=None):
        if parameter_type in {"month", "year"}:
            return {
                'status': 'INFO',
                'message': (
                    '📌 Laporan produksi bulanan/tahunan membutuhkan '
                    'agregasi kalender sheet Spreadsheet C. Perlu verifikasi.'
                ),
            }

        sheets = self.service.adapter.sheets()

        selected, second = self._resolve_selection(
            sheets, parameter, parameter_type
        )
        if selected is None:
            status_code, msg = second
            return {'status': status_code, 'message': msg}
        period_label = second

        # Shift filter
        filters = filters or {}
        shift_filter = str(filters.get('shift') or '').strip().upper()
        if shift_filter:
            if shift_filter.isdigit():
                shift_filter = f"S{shift_filter}"
            token = (
                shift_filter
                if shift_filter.startswith('S')
                else f"S{shift_filter}"
            )
            selected = [
                s for s in selected
                if s.split(' ', 1)[-1].upper() == token
            ]

        # Period context (dengan suffix per shift / per produk)
        period_context = f"{CAL} {period_label}"
        if parameter_type in {"today_shift", "yesterday_shift"}:
            period_context += " · Per Shift"
        elif parameter_type in {"today_product", "yesterday_product"}:
            period_context += " · Per Produk"

        # Header selalu ditampilkan untuk periode valid
        header_lines = [
            f"{FACTORY} *LAPORAN PRODUKSI*",
            period_context,
            _SEPARATOR_DOUBLE,
        ]

        if not selected:
            return {
                'status': 'SUCCESS',
                'message': "\n".join(header_lines + [
                    "",
                    empty_state(
                        "Tidak ada data produksi untuk periode yang diminta."
                    ),
                    "",
                    _SEPARATOR_DOUBLE,
                ]),
            }

        totals: dict[str, float] = {}
        total_all = 0.0
        any_rendered = False
        body_lines: list[str] = []
        first_shift = True

        for sheet in selected:
            shift_num = _shift_number(sheet)
            data = self.service.adapter.get_production_for_sheet(sheet)
            products = data.get("products", []) if isinstance(data, dict) else []
            products = self._apply_filters(products, filters)
            products = [p for p in products if self._has_data(p)]

            if not products:
                continue

            any_rendered = True

            if not first_shift:
                body_lines.append("")
                body_lines.append(_SEPARATOR_PRODUCT)
            first_shift = False

            body_lines.append("")
            body_lines.append(f"{_SHIFT_EMOJI} *SHIFT {shift_num}*")

            for p_idx, product in enumerate(products):
                if p_idx > 0:
                    body_lines.append("")
                    body_lines.append(_SEPARATOR_PRODUCT)
                body_lines.append("")
                body_lines.extend(self._product_lines(product))
                total_all += float(product.get("total_produksi") or 0)
                name = product.get("keterangan") or "Tanpa keterangan"
                totals[name] = totals.get(name, 0.0) + float(
                    product.get("total_produksi") or 0
                )

        if not any_rendered:
            return {
                'status': 'SUCCESS',
                'message': "\n".join(header_lines + [
                    "",
                    empty_state(
                        "Tidak ada data produksi untuk periode yang diminta."
                    ),
                    "",
                    _SEPARATOR_DOUBLE,
                ]),
            }

        # Rekap + total footer
        group_by = parameter_type in {"today_product", "yesterday_product"}
        footer_lines: list[str] = []

        if group_by and totals:
            footer_lines.append("")
            footer_lines.append(_SEPARATOR_DOUBLE)
            footer_lines.append(f"{CHART} *Rekap Per Produk*")
            for name, total in sorted(
                totals.items(), key=lambda kv: -kv[1]
            ):
                footer_lines.append(
                    f"{_INDENT}{BULLET} "
                    f"{name:<{_PRODUCTION_LINE_WIDTH}}: "
                    f"{format_qty(total)}"
                )
            footer_lines.append(_SEPARATOR_DOUBLE)
            if total_all > 0:
                footer_lines.append(
                    f"{TREND} *Total produksi: {format_qty(total_all)}*"
                )
                footer_lines.append(_SEPARATOR_DOUBLE)
        elif total_all > 0:
            footer_lines.append("")
            footer_lines.append(_SEPARATOR_DOUBLE)
            footer_lines.append(
                f"{TREND} *Total produksi: {format_qty(total_all)}*"
            )
            footer_lines.append(_SEPARATOR_DOUBLE)

        return {
            'status': 'SUCCESS',
            'message': "\n".join(header_lines + body_lines + footer_lines),
        }


# Alias kompatibilitas.
ProduksiReport = ProductionReport

__all__ = ["ProductionReport", "ProduksiReport"]