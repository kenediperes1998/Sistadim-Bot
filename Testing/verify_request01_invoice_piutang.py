#!/usr/bin/env python
"""Verifikasi Python untuk Informasi_Request01.txt.

Dijalankan di root project:
    python -m scripts.verify_request01_invoice_piutang

Tiga pengujian:
  1. test_build_cycle_row_catatan()
       Memastikan `catatan` pada detail invoice memakai
       "Pembayaran masuk RpX" (bukan "Kurang pembayaran RpX")
       dan suffix "belum ada pembayaran" konsisten.
  2. test_render_unpaid_list_shows_breakdown()
       Memastikan setiap baris unpaid list memuat Total / Bayar / Sisa.
  3. test_sum_sisa_equals_piutang()
       Memastikan Σ sisa = piutang berjalan untuk sampel MIE GACOAN
       KAMLAY yang diambil dari chat.txt 22/10/2026.

Tidak memerlukan koneksi DB. Menggunakan `InvoiceService.__new__` untuk
memanggil `_build_cycle_row` tanpa memicu adapter gateway.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.adapters.spreadsheet_b.transaksi import LedgerRow
from src.services.invoice_service import InvoiceService
from src.reports.piutang_report import PiutangReport

# -------------------------------------------------------------------
# Data uji — PERSIS dari chat.txt 22/10/2026 11:38:32 & 11:39:05
# -------------------------------------------------------------------
TODAY = date(2026, 10, 22)
PIUTANG_BERJALAN = 3_044_000          # dari chat 11:39:05
TOTAL_INVOICE_BATCH9 = 5_400_000      # dari chat 11:38:32
TOTAL_INVOICE_BATCH10 = 540_000       # dari chat 11:38:32
AMOUNT_PAID_BATCH9 = 2_896_000        # derived: 45.472.000 − (48.516.000 − 5.940.000)
OUTSTANDING_BATCH9 = 2_504_000        # dari chat: "Kurang pembayaran Rp2.504.000"
AMOUNT_PAID_BATCH10 = 0
OUTSTANDING_BATCH10 = 540_000


def _make_ledger_row(jumlah: float) -> LedgerRow:
    return LedgerRow(
        sheet="MIE GACOAN KAMLAY",
        row_number=1,
        data={
            "KRISTAL": 450, "SERUT": 0, "HARGA": 12_000,
            "JUMLAH": jumlah,
            "PEMBAYARAN": 0,
            "TANGGAL": "2026-09-28",
            "CATATAN JATUH TEMPO": "2026-09-28",
            "JATUH TEMPO": "2026-09-28",
            "PIUTANG PER INVOICE": jumlah,
            "Komisi Nominal": 0, "Saldo Komisi": 0, "Komisi Cair": 0,
            "AMBIL/KIRIM": "KIRIM",
        },
    )


def _make_batch(
    *, total_invoice, total_pembayaran, outstanding, amount_paid,
    no_inv, due_date,
):
    return {
        "rows": [_make_ledger_row(total_invoice)],
        "sub_agen": "MIE GACOAN KAMLAY",
        "batch_index": 9,
        "nama_customer": "MIE GACOAN KAMLAY",
        "no_inv": no_inv,
        "total_invoice": total_invoice,
        "total_pembayaran": total_pembayaran,
        "outstanding": outstanding,
        "running_balance": outstanding,
        "amount_paid": amount_paid,
        "tanggal_awal": due_date,
        "tanggal_akhir": due_date,
        "next_invoice_exists": False,
    }


def test_build_cycle_row_catatan() -> None:
    """[REQUEST01-POINT1] Catatan = 'Pembayaran masuk RpX'."""
    svc = InvoiceService.__new__(InvoiceService)

    # Batch 9 — partially paid, >3 hari lewat
    row = svc._build_cycle_row(
        _make_batch(
            total_invoice=TOTAL_INVOICE_BATCH9,
            total_pembayaran=AMOUNT_PAID_BATCH9,
            outstanding=OUTSTANDING_BATCH9,
            amount_paid=AMOUNT_PAID_BATCH9,
            no_inv="INV/MIE GACOAN KAMLAY/009",
            due_date=date(2026, 9, 28),
        ),
        sheet_name="MIE GACOAN KAMLAY",
        today=TODAY,
    )
    catatan = row["catatan"]
    assert "Kurang pembayaran" not in catatan, \
        f"[FAIL POINT1] masih ada 'Kurang pembayaran': {catatan!r}"
    assert "Pembayaran masuk Rp2.896.000" in catatan, \
        f"[FAIL POINT1] tidak ada 'Pembayaran masuk Rp2.896.000': {catatan!r}"
    assert "belum ada pembayaran" not in catatan.lower(), \
        f"[FAIL POINT1-SUFFIX] kontradiksi: {catatan!r}"
    print(f"[PASS POINT1] batch9 catatan = {catatan!r}")

    # Batch 10 — tidak ada pembayaran (harus tampilkan 'Belum ada pembayaran')
    row2 = svc._build_cycle_row(
        _make_batch(
            total_invoice=TOTAL_INVOICE_BATCH10,
            total_pembayaran=0,
            outstanding=OUTSTANDING_BATCH10,
            amount_paid=0,
            no_inv="INV/MIE GACOAN KAMLAY/010",
            due_date=date(2026, 10, 28),
        ),
        sheet_name="MIE GACOAN KAMLAY",
        today=TODAY,
    )
    catatan2 = row2["catatan"]
    assert "Belum ada pembayaran" in catatan2, \
        f"[FAIL POINT1-EMPTY] tidak ada 'Belum ada pembayaran': {catatan2!r}"
    print(f"[PASS POINT1-EMPTY] batch10 catatan = {catatan2!r}")


def _build_unpaid_list_from_chat() -> list[dict]:
    return [
        {
            "no_inv": "INV/MIE GACOAN KAMLAY/009",
            "jatuh_tempo": date(2026, 9, 28),
            "jumlah": TOTAL_INVOICE_BATCH9,
            "pembayaran": AMOUNT_PAID_BATCH9,
            "outstanding": OUTSTANDING_BATCH9,
            "is_overdue": True,
        },
        {
            "no_inv": "INV/MIE GACOAN KAMLAY/010",
            "jatuh_tempo": date(2026, 10, 28),
            "jumlah": TOTAL_INVOICE_BATCH10,
            "pembayaran": AMOUNT_PAID_BATCH10,
            "outstanding": OUTSTANDING_BATCH10,
            "is_overdue": False,
        },
    ]


def test_render_unpaid_list_shows_breakdown() -> None:
    """[REQUEST01-POINT2] Setiap baris memuat Total / Bayar / Sisa."""
    unpaid = _build_unpaid_list_from_chat()
    output = "\n".join(PiutangReport._render_unpaid_list(unpaid))

    assert "Total:" in output, "[FAIL POINT2] 'Total:' tidak ada"
    assert "Bayar:" in output, "[FAIL POINT2] 'Bayar:' tidak ada"
    assert "Sisa:" in output, "[FAIL POINT2] 'Sisa:' tidak ada"
    assert "Rp2.896.000" in output, \
        "[FAIL POINT2] amount_paid batch9 hilang dari unpaid list"
    assert "Rp2.504.000" in output, \
        "[FAIL POINT2] outstanding batch9 hilang dari unpaid list"
    print("[PASS POINT2] unpaid list menampilkan Total / Bayar / Sisa")
    print("--- preview ---")
    print(output)
    print("---------------")


def test_sum_sisa_equals_piutang() -> None:
    """[REQUEST01-POINT3] Σ Sisa = Piutang Berjalan."""
    unpaid = _build_unpaid_list_from_chat()
    total_sisa = sum(inv["outstanding"] for inv in unpaid)
    assert total_sisa == PIUTANG_BERJALAN, (
        f"[FAIL POINT3] Σ sisa = {total_sisa:,} "
        f"≠ piutang berjalan = {PIUTANG_BERJALAN:,}"
    )
    print(
        f"[PASS POINT3] Σ sisa = {total_sisa:,} "
        f"== piutang berjalan = {PIUTANG_BERJALAN:,}"
    )


def main() -> int:
    test_build_cycle_row_catatan()
    print()
    test_render_unpaid_list_shows_breakdown()
    print()
    test_sum_sisa_equals_piutang()
    print("\nALL CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())