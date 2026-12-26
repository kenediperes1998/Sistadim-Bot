#!/usr/bin/env python3
"""Tampilkan isi invoice batch BELUM LUNAS untuk agen tertentu.

Format kolom mengikuti export Excel `invoice_GRAHA_015.xlsx`:

    TANGGAL | NAMA AGEN | KRISTAL | SERUT | HARGA | JUMLAH
    -------------------------------------------------------
    01-10-2026 | GRAHA   |    50   |   9   | 11000 |   649000
    ...
    -------------------------------------------------------
    TOTAL    |         |   665   |       |       |  8393000
    TOTAL    |         |         |       |       |  8393000
    Note : Pembayaran Harap Transfer ke BANK BCA 287 2922777
           A/N DINGIN ES BERSAMA CV

[FIX-PARSE-DISPLAY]
    Angka dari `staging_master` (kolom TEXT, passthrough dari
    Spreadsheet B) dapat berbentuk format locale ("1.100.000",
    "Rp 11.000", "1,100,000"). Versi sebelumnya memakai
    `Decimal(str(value))` yang GAGAL pada format ribuan dan
    menghasilkan 0, sehingga kolom HARGA/JUMLAH tampil 0 padahal
    `batch_summary.outstanding` (dihitung `derivasi.parse_number`)
    tidak 0. Perbaikan: pakai `derivasi.parse_number` (kanonik)
    untuk konsistensi dengan `derive_worker._materialize_batch_summary`.

[READ-ONLY] Tidak ada penulisan DB.

Penggunaan:
    python -m scripts.show_invoice_unpaid
    python -m scripts.show_invoice_unpaid "ACONG GROUP"
    python -m scripts.show_invoice_unpaid "ACONG GROUP" --sub-agen "ACONG KIRIM"
    python -m scripts.show_invoice_unpaid "ACONG GROUP" --color pink
    python -m scripts.show_invoice_unpaid "ACONG GROUP" > /tmp/out.txt
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))

from src.services.invoice_service import InvoiceService
from src.reports.invoice_report import INVOICE_COLOR_MAP, InvoiceReport
from src.ui import format_date, format_idr


# ---------------------------------------------------------------------------
# Helper — parser angka kanonik
# ---------------------------------------------------------------------------
def _num(value) -> float:
    """Parse angka (ID/EN/Rp) → float. 0 bila tidak dapat di-parse.

    [FIX-PARSE-DISPLAY] Memakai `derivasi.parse_number` (bukan
    `Decimal(str(value))`) agar:
      - "1.100.000"  → 1100000.0
      - "1,100,000"  → 1100000.0
      - "Rp 11.000"  → 11000.0
      - "11.000,50"  → 11000.5
    Konsisten dengan `derive_worker._materialize_batch_summary`
    sehingga TOTAL JUMLAH di output = `batch_summary.total_invoice`.
    """
    from src.services.derivasi import parse_number
    n = parse_number(value)
    return float(n) if n is not None else 0.0


def _resolve_sheet(svc: InvoiceService, query: str) -> str:
    available = svc.list_sheets()
    if not available:
        raise SystemExit("Tidak ada sheet agen di v_ledger_b.")
    if query in available:
        return query
    low = query.lower()
    matches = [s for s in available if low in s.lower()]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        hint = [s for s in available if low[:4] in s.lower()][:8]
        raise SystemExit(
            f"Sheet '{query}' tidak ditemukan.\nKandidat mirip: {hint}"
        )
    raise SystemExit(f"Sheet ambigu untuk '{query}': {matches}")


# ---------------------------------------------------------------------------
# Render satu batch
# ---------------------------------------------------------------------------
def _render_batch(batch: dict, tx_rows: list[dict], note: str) -> None:
    from src.ui import parse_date as _parse_date
    tx_sorted = sorted(
        tx_rows,
        key=lambda r: _parse_date(r.get("tanggal"), serial=True) or date.min,
    )
    batch_idx = batch.get("batch_index", "?")
    no_inv = batch.get("no_inv") or "-"
    sub_agen = (batch.get("sub_agen") or "-")
    periode_awal = format_date(batch.get("tanggal_awal"), serial=True)
    periode_akhir = format_date(batch.get("tanggal_akhir"), serial=True)
    due = format_date(batch.get("jatuh_tempo"), serial=True)
    status = batch.get("status") or "-"
    outstanding = batch.get("outstanding") or 0

    print("=" * 78)
    print(f"BATCH {batch_idx:>3}   no_inv={no_inv}   sub_agen={sub_agen}")
    print(f"Periode : {periode_awal} s/d {periode_akhir}")
    print(f"Jatuh   : {due}   Status : {status}   "
          f"Outstanding : {format_idr(outstanding)}")
    print("-" * 78)

    header = (
        f"{'TANGGAL':<11} {'NAMA':<22} "
        f"{'KRISTAL':>8} {'SERUT':>6} {'HARGA':>10} {'JUMLAH':>14}"
    )
    print(header)
    print("-" * 78)
    
    from src.ui import parse_date as _parse_date
    tx_sorted = sorted(
        tx_rows,
        key=lambda r: _parse_date(r.get("tanggal"), serial=True) or date.min,
    )

    sum_kristal = 0.0
    sum_serut = 0.0
    sum_jumlah = 0.0
    first_row = True
    for t in tx_sorted:
        k = _num(t.get("kristal"))
        s = _num(t.get("serut"))
        h = _num(t.get("harga"))
        j = _num(t.get("jumlah"))
        sum_kristal += k
        sum_serut += s
        sum_jumlah += j

        nama = (t.get("sub_agen") or t.get("nama_customer") or "").strip()
        nama_display = nama if first_row else ""
        first_row = False

        tanggal = format_date(t.get("tanggal"), serial=True)
        print(
            f"{tanggal:<11} {nama_display:<22} "
            f"{int(round(k)):>8,} {int(round(s)):>6,} "
            f"{int(round(h)):>10,} {int(round(j)):>14,}"
            .replace(",", ".")
        )

    print("-" * 78)
    print(
        f"{'TOTAL':<11} {'':<22} "
        f"{int(round(sum_kristal)):>8,} {'':>6} {'':>10} "
        f"{int(round(sum_jumlah)):>14,}"
        .replace(",", ".")
    )
    print(
        f"{'TOTAL':<11} {'':<22} "
        f"{'':>8} {'':>6} {'':>10} {int(round(sum_jumlah)):>14,}"
        .replace(",", ".")
    )
    print("-" * 78)
    print(note)
    print("=" * 78)
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Tampilkan isi invoice batch BELUM LUNAS "
                    "(format Excel invoice_GRAHA_015.xlsx).",
    )
    parser.add_argument("agen", nargs="?", default="ACONG GROUP",
                        help="Nama agen/sheet (default: ACONG GROUP)")
    parser.add_argument("--color", choices=list(INVOICE_COLOR_MAP.keys()),
                        default=None,
                        help="Warna note bank; default hijau (sesuai Excel)")
    parser.add_argument("--sub-agen", default=None,
                        help="Filter sub_agen opsional (mis. ACONG KIRIM)")
    parser.add_argument("--limit", type=int, default=None,
                        help="Batas jumlah batch yang ditampilkan")
    args = parser.parse_args(argv)

    svc = InvoiceService()
    sheet = _resolve_sheet(svc, args.agen)
    today = date.today()

    batches_all = svc.business_rows(sheet, today=today)
    unpaid = [b for b in batches_all if b.get("is_unpaid")]

    if args.sub_agen:
        target = args.sub_agen.strip().lower()
        unpaid = [
            b for b in unpaid
            if (str(b.get("sub_agen") or "").strip().lower() == target)
        ]

    unpaid.sort(
        key=lambda b: (int(b.get("batch_index") or 0),
                       str(b.get("sub_agen") or ""))
    )
    if args.limit:
        unpaid = unpaid[: max(args.limit, 1)]

    if not unpaid:
        print(
            f"Tidak ada batch BELUM LUNAS untuk agen '{sheet}'"
            + (f" sub_agen '{args.sub_agen}'" if args.sub_agen else "")
            + f" (dari total {len(batches_all)} batch)."
        )
        return 0

    unpaid_ids = {b["batch_id"] for b in unpaid}
    tx_all = svc.business_rows(sheet, today=today, expand=True)
    by_batch: dict[str, list[dict]] = {}
    for t in tx_all:
        bid = t.get("batch_id")
        if bid in unpaid_ids:
            by_batch.setdefault(bid, []).append(t)

    note = InvoiceReport.note_for_color(args.color)

    print(f"# Sheet     : {sheet}")
    print(f"# Batch      : {len(unpaid)} BELUM LUNAS "
          f"dari {len(batches_all)} total")
    print(f"# Outstanding: "
          f"{format_idr(sum(float(b.get('outstanding') or 0) for b in unpaid))}")
    print()

    for b in unpaid:
        _render_batch(b, by_batch.get(b["batch_id"], []), note)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())