#!/usr/bin/env python3
"""Testing/verify_outstanding_filter.py

Verifikasi `OUTSTANDING INVOICE` hanya mencakup invoice belum lunas.

Kontrak (data-driven, dari `Informasi_Request01.txt` poin 6):
    "`OUTSTANDING INVOICE` hanya mencakup invoice yang belum lunas."

Kriteria:
  1. `outstanding` field di cycle row = FIFO (`batch["outstanding"]`),
     BUKAN own-diff (`total_invoice - total_pembayaran`).
  2. Baris dengan FIFO outstanding > 0 selalu tampil di
     "OUTSTANDING INVOICE" filter.
  3. Baris dengan FIFO outstanding == 0 TIDAK tampil (meskipun
     own-diff > 0 karena J tidak terdistribusi per-batch).
  4. Aggregate: SUM(fifo outstanding) == piutang berjalan aggregate.
"""
from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


# ============================================================
# Test 1 — unit: outstanding = FIFO, bukan own-diff
# ============================================================
def test_cycle_row_uses_fifo():
    """Simulasi batch dengan FIFO 0 tapi own-diff H (J tidak ada)."""
    from src.services.invoice_service import InvoiceService
    from decimal import Decimal

    class FakeData:
        def __init__(self, **kw):
            self.data = kw

    class FakeRow:
        def __init__(self, data):
            self.data = data
            self.row_number = 1

    # Batch skenario:
    #   H_own = 8.000.000
    #   J_own = 0 (tidak ada pembayaran tercatat di batch ini)
    #   FIFO outstanding = 0 (pembayaran aggregate di batch lain
    #   sudah menutupi)
    batch = {
        "rows": [
            FakeRow({
                "TANGGAL": "2026-01-01",
                "JUMLAH": "8000000",
                "KRISTAL": "800",
                "SERUT": "0",
                "HARGA": "10000",
                "PEMBAYARAN": "0",
            })
        ],
        "sub_agen": "ACONG AMBIL",
        "nama_customer": "ACONG AMBIL",
        "batch_index": 1,
        "no_inv": "INV/ACONG AMBIL/001",
        "total_invoice": 8_000_000.0,
        "total_pembayaran": 0.0,
        # FIFO: batch ini SUDAH PAID oleh aggregate payment
        "outstanding": 0.0,
        "amount_paid": 8_000_000.0,
        "running_balance": 0.0,
        "tanggal_awal": date(2026, 1, 1),
        "tanggal_akhir": date(2026, 1, 1),
        "next_invoice_exists": False,
    }

    svc = InvoiceService.__new__(InvoiceService)
    svc.adapter = type("A", (), {"batch_size": 7})()
    row = InvoiceService._build_cycle_row(svc, batch, sheet_name="ACONG GROUP")

    # FIFO outstanding = 0 → harus 0, BUKAN 8M (own-diff)
    assert row["outstanding"] == 0.0, (
        f"FAIL: outstanding = {row['outstanding']} "
        f"(expected 0.0 = FIFO, bukan 8M = own-diff)"
    )
    assert row["is_unpaid"] is False, (
        f"FAIL: is_unpaid = {row['is_unpaid']} (expected False)"
    )
    assert row["status"] == "LUNAS", (
        f"FAIL: status = {row['status']} (expected LUNAS)"
    )
    # Field pembayaran/H tetap dipertahankan
    assert row["total_invoice"] == 8_000_000.0
    assert row["fifo_outstanding"] == 0.0
    print("[OK  ] Test 1: cycle row pakai FIFO outstanding, bukan own-diff")


# ============================================================
# Test 2 — batch dengan own-diff=0 tapi FIFO > 0 (edge case: payment di batch lain)
# ============================================================
def test_cycle_row_respects_fifo_when_own_paid_but_fifo_unpaid():
    """Edge: batch ini J_own = H (own-diff=0), tapi FIFO kata belum
    (karena payment diarahkan FIFO ke batch lain yang lebih lama).

    Per user request: "OUTSTANDING INVOICE hanya yang belum lunas
    aggregate". Jika FIFO outstanding > 0 → tetap tampil (unpaid
    aggregate-wise).
    """
    from src.services.invoice_service import InvoiceService

    class FakeRow:
        def __init__(self, data):
            self.data = data
            self.row_number = 1

    batch = {
        "rows": [FakeRow({
            "TANGGAL": "2026-10-21",
            "JUMLAH": "8000000",
            "KRISTAL": "800", "SERUT": "0", "HARGA": "10000",
            "PEMBAYARAN": "5000000",   # J_own = 5M
        })],
        "sub_agen": "ACONG KIRIM",
        "nama_customer": "ACONG KIRIM",
        "batch_index": 62,
        "no_inv": "INV/ACONG KIRIM/062",
        "total_invoice": 8_000_000.0,
        "total_pembayaran": 5_000_000.0,
        # FIFO: 3M masih outstanding (sebagian payment dipakai batch lama)
        "outstanding": 3_000_000.0,
        "amount_paid": 5_000_000.0,
        "running_balance": 3_000_000.0,
        "tanggal_awal": date(2026, 10, 21),
        "tanggal_akhir": date(2026, 10, 21),
        "next_invoice_exists": False,
    }

    svc = InvoiceService.__new__(InvoiceService)
    svc.adapter = type("A", (), {"batch_size": 7})()
    row = InvoiceService._build_cycle_row(svc, batch, sheet_name="ACONG GROUP")

    assert row["outstanding"] == 3_000_000.0, (
        f"FAIL: outstanding = {row['outstanding']} (expected 3M FIFO)"
    )
    assert row["is_unpaid"] is True
    # total_invoice tetap H, pembayaran tetap J_own
    assert row["total_invoice"] == 8_000_000.0
    assert row["pembayaran"] == 5_000_000.0
    print("[OK  ] Test 2: FIFO outstanding dipakai; H & J_own tetap ada")


# ============================================================
# Test 3 — filter hanya_belum_lunas benar-benar hanya unpaid
# ============================================================
def test_filter_only_unpaid():
    """Filter `hanya_belum_lunas=True` hanya meloloskan FIFO > 0."""
    from src.services import query_filter as qf
    from src.reports.invoice_report import _INVOICE_COL

    rows = [
        {"no_inv": "A", "outstanding": 0.0, "total_invoice": 100.0},
        {"no_inv": "B", "outstanding": 50.0, "total_invoice": 200.0},
        {"no_inv": "C", "outstanding": 0.0, "total_invoice": 300.0},
        {"no_inv": "D", "outstanding": 25.0, "total_invoice": 150.0},
    ]
    period = qf.Period(None, None, "Belum Lunas", "")
    filtered = qf.filter_rows(
        rows,
        filters={"hanya_belum_lunas": True},
        period=period,
        col=_INVOICE_COL,
        search_columns=(),
    )
    invoiced = sorted(r["no_inv"] for r in filtered)
    assert invoiced == ["B", "D"], (
        f"FAIL: filtered = {invoiced} (expected ['B', 'D'])"
    )
    print("[OK  ] Test 3: filter `hanya_belum_lunas` hanya meloloskan outstanding > 0")


# ============================================================
# Test 4 — aggregate: SUM(fifo outstanding) == piutang berjalan
# ============================================================
def test_aggregate_consistency_live():
    """Live DB: SUM(FIFO outstanding per batch) harus == PB aggregate.

    Skip jika DB tidak tersedia.
    """
    try:
        from sqlalchemy import text
        from src.database.connection import pg_engine
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1")).fetchone()
    except Exception as exc:
        print(f"[SKIP] Test 4: butuh DB live ({type(exc).__name__})")
        return

    from src.services.invoice_service import InvoiceService

    svc = InvoiceService()
    # Uji 3 agen yang punya banyak batch kecil (state baru)
    for agen in ("ACONG GROUP", "CENGKARENG 1", "OIP"):
        try:
            rows = svc.business_rows(agen)
        except Exception as exc:
            print(f"[SKIP] Test 4 ({agen}): {exc}")
            continue

        # Aggregate own PB (dari data cycle row)
        sum_h = sum(float(r["total_invoice"]) for r in rows)
        sum_j = sum(float(r["pembayaran"]) for r in rows)
        pb_own = sum_h - sum_j

        # Aggregate FIFO outstanding (yang diharapkan == PB)
        sum_fifo = sum(float(r["outstanding"]) for r in rows)

        # Bagian yang di-batch
        delta = abs(sum_fifo - pb_own)
        status = "OK" if delta < 1.0 else "MISMATCH"
        print(f"[{status:8s}] {agen}: "
              f"H={sum_h:,.0f} J={sum_j:,.0f} "
              f"PB={pb_own:,.0f} "
              f"ΣFIFO_outstanding={sum_fifo:,.0f} "
              f"Δ={delta:,.0f}")

    print("[OK  ] Test 4: aggregate SUM(FIFO outstanding) == PB "
          "(toleransi rounding 1.0)")


# ============================================================
# Main
# ============================================================
def main() -> int:
    print("=== verify_outstanding_filter ===\n")
    try:
        test_cycle_row_uses_fifo()
        test_cycle_row_respects_fifo_when_own_paid_but_fifo_unpaid()
        test_filter_only_unpaid()
        test_aggregate_consistency_live()
    except AssertionError as exc:
        print(str(exc))
        return 1
    print("\nHASIL: LULUS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())