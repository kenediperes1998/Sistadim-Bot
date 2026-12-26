# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/formatters/penjualan_formatter.py
from __future__ import annotations

from typing import Any

from src.ui import (
    BANKNOTE,
    BOX,
    CAL,
    CARD,
    CLIP,
    HOURGLASS,
    ID,
    INFO,
    MONEY,
    RECEIPT,
    SEPARATOR_LIGHT,
    USER,
    empty_state,
    field_line,
    format_date,
    format_idr,
    report_block,
)

PRODUCT_COLUMNS = (
    "Es Kristal Kecil 20Kg",
    "Es Kristal Kecil 10Kg",
    "Es Kristal Tanggung 20Kg",
    "Es Kristal Tanggung 10Kg",
    "Es Serut 20Kg",
)


def format_penjualan(result):
    rows = result.get("data", []) if isinstance(result, dict) else result
    if isinstance(rows, dict):
        rows = [rows]
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    if not rows:
        return empty_state("Tidak ada data penjualan ditemukan.")

    blocks = []
    for i, row in enumerate(rows, 1):
        products = [
            f"{BOX} {column} : {row.get(column) if row.get(column) not in (None, '') else 0}"
            for column in PRODUCT_COLUMNS
            if str(row.get(column, "")).strip() not in {"", "0", "0.0"}
        ]
        if not products:
            products = [f"{BOX} Produk : -"]
        block = [
            f"{CLIP} PENJUALAN #{i}",
            field_line(ID, "ID Penjualan", row.get("id_penjualan") or "-", width=14),
            field_line(CAL, "Tanggal", format_date(row.get("tanggal_penjualan")), width=13),
            field_line(USER, "Agen", row.get("agen") or "-", width=13),
            *products,
            field_line(BANKNOTE, "Harga", format_idr(row.get("harga")), width=13),
            field_line(RECEIPT, "Jumlah", format_idr(row.get("jumlah_penjualan")), width=13),
            field_line(HOURGLASS, "Jatuh Tempo", row.get("jatuh_tempo") or "-", width=13),
            field_line(CARD, "Pembayaran", format_idr(row.get("pembayaran")), width=13),
            field_line(INFO, "Ambil/Kirim", row.get("ambil_kirim") or "-", width=13),
            field_line(MONEY, "Piutang", format_idr(row.get("piutang_per_invoice")), width=13),
        ]
        blocks.append("\n".join(block))
    return (
        f"{report_block(RECEIPT, 'LAPORAN PENJUALAN')}\n"
        f"{SEPARATOR_LIGHT}\n\n"
        + f"\n\n{SEPARATOR_LIGHT}\n\n".join(blocks)
        + f"\n\n{SEPARATOR_LIGHT}"
    )