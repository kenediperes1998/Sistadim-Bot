# /home/nitesane98/Documents/Sistadim-ERP/src/sync/transforms/spreadsheet_c.py
"""Transform Spreadsheet C → 4 tabel operasional PG.

ETL pasif: iterasi baris, ekstraksi cell, delegasi keputusan bisnis ke
``src/services/*``. Tidak ada aturan bisnis di sini.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from src.services.cctv_service import (
    cctv_catatan,
    classify_status,
    compute_selisih,
)
from src.services.pengiriman_service import (
    build_supir_lookup,
    lookup_supir,
)
from src.services.produk_service import (
    aggregate_cctv_kristal_kecil,
    canonical_produk_code,
)
from src.services.produksi_service import (
    aggregate_m2,
    compute_jumlah,
    is_empty_produksi_row,
    pick_stok_akhir,
)
from src.sync.mapping import C_TARGETS

_ID_MONTHS: dict[str, int] = {
    "JANUARI": 1, "JAN": 1, "JANUARY": 1,
    "FEBRUARI": 2, "FEB": 2, "PEBRUARI": 2, "PEB": 2, "FEBRUARY": 2,
    "MARET": 3, "MAR": 3, "MARCH": 3,
    "APRIL": 4, "APR": 4,
    "MEI": 5, "MAY": 5,
    "JUNI": 6, "JUN": 6, "JUNE": 6,
    "JULI": 7, "JUL": 7, "JULY": 7,
    "AGUSTUS": 8, "AGU": 8, "AGS": 8, "AUG": 8, "AUGUST": 8,
    "SEPTEMBER": 9, "SEP": 9, "SEPT": 9,
    "OKTOBER": 10, "OKT": 10, "OCT": 10, "OCTOBER": 10,
    "NOVEMBER": 11, "NOV": 11,
    "DESEMBER": 12, "DES": 12, "DEC": 12, "DECEMBER": 12,
}
_MONTH_KEYS_SORTED = tuple(sorted(_ID_MONTHS.keys(), key=len, reverse=True))
_DAY_SHIFT_RE = re.compile(r"^(\d{1,2})\s*S(\d+)$", re.IGNORECASE)
_MASTER_RE = re.compile(r"\bmaster\b", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(20\d{2})\b")

SHIFT_FORMAT = "S{n}"
PENGIRIMAN_START_ROW = 3
PENGIRIMAN_END_ROW = 14


def is_master_sheet(sheet_name: str) -> bool:
    return bool(_MASTER_RE.search(str(sheet_name or "")))


def get_period_from_spreadsheet_title(title: str) -> tuple[int | None, int | None]:
    text = " ".join(str(title or "").upper().split())
    if not text:
        return None, None
    year: int | None = None
    m = _YEAR_RE.search(text)
    if m:
        year = int(m.group(1))
    month: int | None = None
    for name in _MONTH_KEYS_SORTED:
        if re.search(rf"\b{re.escape(name)}\b", text):
            month = _ID_MONTHS[name]
            break
    return year, month


def parse_sheet_day_shift(sheet_name: str) -> tuple[int | None, str | None]:
    name = str(sheet_name or "").strip()
    if not name or is_master_sheet(name):
        return None, None
    m = _DAY_SHIFT_RE.match(name)
    if not m:
        return None, None
    day = int(m.group(1))
    shift_num = int(m.group(2))
    if not (1 <= day <= 31):
        return None, None
    return day, SHIFT_FORMAT.format(n=shift_num)


def get_tanggal_shift_from_sheet(sheet_name, *, spreadsheet_title=None):
    day, shift = parse_sheet_day_shift(sheet_name)
    if day is None or shift is None:
        return None, None
    year: int | None = None
    month: int | None = None
    if spreadsheet_title:
        year, month = get_period_from_spreadsheet_title(spreadsheet_title)
    if not year or not month:
        now = datetime.now()
        year = year or now.year
        month = month or now.month
    try:
        iso = date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None, None
    return iso, shift


def is_empty(v: Any) -> bool:
    return v is None or (isinstance(v, str) and v.strip() == "")


def parse_number(v: Any) -> float | None:
    """Parsing angka mentah dari Spreadsheet C (formula + koma). Teknis ETL."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s == "":
        return None
    if s.startswith("="):
        expr = s[1:].strip()
        if re.fullmatch(r"[\d\s+\-*/().]+", expr):
            try:
                return float(eval(expr, {"__builtins__": {}}, {}))
            except Exception:
                return None
        return None
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _cell(row: Any, col_1based: int) -> Any:
    if not isinstance(row, list):
        return None
    idx = col_1based - 1
    if idx < 0 or idx >= len(row):
        return None
    return row[idx]


def _find_row(rows: list, text: str) -> int | None:
    text_up = str(text).upper()
    for i, row in enumerate(rows):
        if not isinstance(row, list):
            continue
        for c in row:
            if c is None:
                continue
            if text_up in str(c).strip().upper():
                return i
    return None


def parse_pengiriman_cctv(rows, tanggal, shift):
    pengiriman_rows: list[dict[str, Any]] = []
    cctv_rows: list[dict[str, Any]] = []

    for r_idx in range(PENGIRIMAN_START_ROW, PENGIRIMAN_END_ROW + 1):
        row = rows[r_idx - 1] if (r_idx - 1) < len(rows) else []
        mobil = _cell(row, 1)
        supir = _cell(row, 2)
        if is_empty(mobil) and is_empty(supir):
            continue

        mobil_s = "" if is_empty(mobil) else str(mobil).strip()
        supir_s = "" if is_empty(supir) else str(supir).strip()

        d = parse_number(_cell(row, 4))
        e = parse_number(_cell(row, 5))
        f = parse_number(_cell(row, 6))
        g = parse_number(_cell(row, 7))
        h = parse_number(_cell(row, 8))
        i = parse_number(_cell(row, 9))
        j = parse_number(_cell(row, 10))
        k = parse_number(_cell(row, 11))

        produk_data = {
            "KT": {"qp": d or 0, "qc": h or 0},
            "KK": {
                "qp": aggregate_cctv_kristal_kecil(e, f),
                "qc": aggregate_cctv_kristal_kecil(i, j),
            },
            "SERUT 20KG": {"qp": g or 0, "qc": k or 0},
        }

        for prod, vals in produk_data.items():
            qp, qc = vals["qp"], vals["qc"]
            if qp == 0 and qc == 0:
                continue
            selisih = compute_selisih(qc, qp)
            status = classify_status(selisih)

            if qp > 0:
                pengiriman_rows.append({
                    "tanggal": tanggal, "shift": shift,
                    "mobil": mobil_s, "supir_kenek": supir_s,
                    "nama_produk": prod, "qty": qp,
                    "selisih": selisih, "catatan": cctv_catatan(qc, qp),
                })

            cctv_rows.append({
                "mobil": mobil_s, "supir_kenek": supir_s,
                "nama_produk": prod,
                "qty_pengiriman": qp, "qty_cctv": qc,
                "selisih": selisih, "status": status,
                "validated_by": "", "validated_at": None, "catatan": "",
            })

    return pengiriman_rows, cctv_rows


def parse_riject(rows, tanggal, shift, supir_lookup):
    out: list[dict[str, Any]] = []
    r0 = _find_row(rows, "PENGEMBALIAN ES")
    if r0 is None:
        return out

    header_row: int | None = None
    for r in range(r0 + 1, min(r0 + 15, len(rows))):
        row = rows[r] if r < len(rows) else []
        if not isinstance(row, list):
            continue
        for c in row:
            if c and "NO. MOBIL" in str(c).upper():
                header_row = r
                break
        if header_row is not None:
            break
    if header_row is None:
        return out

    header = rows[header_row] if header_row < len(rows) else []
    product_cols: dict[int, str] = {}
    if isinstance(header, list):
        for c_idx, c in enumerate(header):
            if not is_empty(c):
                prod = str(c).strip().upper()
                if prod in ["KRISTAL", "10 KG", "SERUT"]:
                    product_cols[c_idx] = prod
    if not product_cols:
        product_cols = {6: "KRISTAL", 7: "10 KG", 8: "SERUT"}

    start = header_row + 1
    end = len(rows)
    for r in range(start, len(rows)):
        row = rows[r] if r < len(rows) else []
        a = _cell(row, 1)
        b = _cell(row, 2)
        if a and "KETERANGAN" in str(a).upper() and b and "STOK AWAL" in str(b).upper():
            end = r
            break

    for r in range(start, end):
        row = rows[r] if r < len(rows) else []
        mobil = _cell(row, 1)
        keterangan = _cell(row, 3)
        rit = _cell(row, 5)
        jam = _cell(row, 6)
        if is_empty(mobil) and is_empty(keterangan):
            continue

        mobil_s = "" if is_empty(mobil) else str(mobil).strip()
        ket_s = "" if is_empty(keterangan) else str(keterangan).strip()
        rit_v = parse_number(rit)
        jam_v = parse_number(jam)
        supir_s = lookup_supir(supir_lookup, mobil_s)

        catatan_parts: list[str] = []
        for col in (10, 11, 12):
            v = _cell(row, col)
            if not is_empty(v):
                catatan_parts.append(str(v).strip())
        catatan = " | ".join(catatan_parts)

        for c_idx, prod in product_cols.items():
            raw_val = row[c_idx] if isinstance(row, list) and c_idx < len(row) else None
            qty = parse_number(raw_val)
            if qty is not None and qty != 0:
                nama_produk = canonical_produk_code(prod, block="pengiriman")
                out.append({
                    "tanggal": tanggal, "shift": shift,
                    "mobil": mobil_s, "supir_kenek": supir_s,
                    "keterangan": ket_s, "rit": rit_v, "jam": jam_v,
                    "nama_produk": nama_produk, "jumlah": qty,
                    "catatan": catatan,
                })

    return out


def parse_produksi(rows, tanggal, shift):
    out: list[dict[str, Any]] = []
    header_row: int | None = None
    for r, row in enumerate(rows):
        if not isinstance(row, list):
            continue
        a = _cell(row, 1)
        b = _cell(row, 2)
        if a and "KETERANGAN" in str(a).upper() and b and "STOK AWAL" in str(b).upper():
            header_row = r
            break
    if header_row is None:
        return out

    start = header_row + 2
    end = len(rows)
    for r in range(start, len(rows)):
        row = rows[r] if r < len(rows) else []
        a = _cell(row, 1)
        if a and "KONDISI VOL AIR" in str(a).upper():
            end = r
            break

    for r in range(start, end):
        row = rows[r] if r < len(rows) else []
        nama = _cell(row, 1)
        if is_empty(nama):
            continue

        nama_s = str(nama).strip()
        nama_norm = canonical_produk_code(nama_s, block="produksi")

        stok_awal = parse_number(_cell(row, 2))
        m1 = parse_number(_cell(row, 3))
        m2 = parse_number(_cell(row, 4))
        m2_10 = parse_number(_cell(row, 5))
        m3 = parse_number(_cell(row, 6))
        pengambilan = parse_number(_cell(row, 7))
        stok_akhir_20 = parse_number(_cell(row, 11))
        stok_akhir_10 = parse_number(_cell(row, 12))

        m2 = aggregate_m2(m2, m2_10)
        stok_akhir = pick_stok_akhir(stok_akhir_20, stok_akhir_10)
        jumlah = compute_jumlah(m1, m2, m3)

        if is_empty_produksi_row(
            stok_awal, m1, m2, m2_10, m3,
            pengambilan, stok_akhir_20, stok_akhir_10,
        ):
            continue

        out.append({
            "tanggal": tanggal, "shift": shift,
            "nama_produk": nama_norm, "satuan": "",
            "stok_awal": stok_awal,
            "m1": m1, "m2": m2, "m3": m3,
            "jumlah": jumlah,
            "pengambilan_mobil": pengambilan,
            "stok_akhir": stok_akhir, "catatan": "",
        })

    return out


def transform_sheet(sheet_name, rows, *, spreadsheet_title=None):
    """Transform satu sheet C menjadi rows per tabel target.

    [FIX P0-06] Setiap baris diberi ``_source_sheet`` = nama sheet fisik
    (mis. "01 S1") agar UpsertEngine dapat melakukan REPLACE per shift
    via ``delete_filters={"_source_sheet": shift_sheet}``.

    [FIX P0-12] ``_source_sheet`` juga menjadi pembeda aman untuk cctv
    yang tidak memiliki kolom tanggal/shift eksplisit: satu mobil dengan
    produk sama di shift berbeda tidak lagi dianggap baris yang sama.
    """
    anomalies: list[str] = []
    if is_master_sheet(sheet_name):
        return {k: [] for k in C_TARGETS}, anomalies

    tanggal, shift = get_tanggal_shift_from_sheet(
        sheet_name, spreadsheet_title=spreadsheet_title,
    )
    if not tanggal or not shift:
        anomalies.append(
            f"[{sheet_name}] Tanggal/shift tidak dapat ditentukan "
            "dari nama sheet (pola '<DD> S#')."
        )
        return {k: [] for k in C_TARGETS}, anomalies

    pengiriman, cctv = parse_pengiriman_cctv(rows, tanggal, shift)
    supir_lookup = build_supir_lookup(pengiriman)
    riject = parse_riject(rows, tanggal, shift, supir_lookup)
    produksi = parse_produksi(rows, tanggal, shift)

    result = {
        "produksi": produksi,
        "cctv": cctv,
        "pengiriman": pengiriman,
        "riject": riject,
    }
    # [FIX P0-06] Isi _source_sheet per baris.
    for table_rows in result.values():
        for row in table_rows:
            row["_source_sheet"] = sheet_name

    return result, anomalies


__all__ = [
    "transform_sheet",
    "get_tanggal_shift_from_sheet",
    "get_period_from_spreadsheet_title",
    "parse_sheet_day_shift",
    "is_master_sheet",
]