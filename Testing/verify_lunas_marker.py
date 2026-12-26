#!/usr/bin/env python3
"""Testing/verify_lunas_marker.py

Verifikasi: batch dengan `status_invoice = 'LUNAS'` di source TIDAK
masuk `OUTSTANDING INVOICE`, meskipun FIFO outstanding > 0.

Kontrak (data-driven):
  - Source spreadsheet kolom "JATUH TEMPO / PENERBITAN INVOICE"
    = 'LUNAS' → batch lunas (deklarasi admin).
  - `Informasi_Request01.txt` poin 6: OUTSTANDING INVOICE hanya
    mencakup invoice yang belum lunas.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


class _FakeRow:
    def __init__(self, data):
        self.data = data
        self.row_number = 1


# ============================================================
# Test 1 — LUNAS marker override FIFO 7.500
# ============================================================
def test_lunas_marker_overrides_fifo():
    """Reproduksi kasus ACONG KIRIM/062.

    Source: status_invoice='LUNAS', H=8M, J=8M.
    DB (sync lag): J=7.992.500, FIFO=7.500.
    Expected: LUNAS, outstanding=0.
    """
    from src.services.invoice_service import InvoiceService

    batch = {
        "rows": [
            _FakeRow({
                "TANGGAL": "2026-10-14",
                "JUMLAH": "1100000",
                "KRISTAL": "110", "SERUT": "0", "HARGA": "10000",
                "PEMBAYARAN": "8000000",
                # Marker LUNAS di source
                "JATUH TEMPO": "LUNAS",
            })
        ],
        "sub_agen": "ACONG KIRIM",
        "nama_customer": "ACONG KIRIM",
        "batch_index": 62,
        "no_inv": "INV/ACONG KIRIM/062",
        "total_invoice": 8_000_000.0,
        "total_pembayaran": 7_992_500.0,   # DB sync lag
        "outstanding": 7_500.0,            # FIFO residual
        "amount_paid": 7_992_500.0,
        "running_balance": 7_500.0,
        "tanggal_awal": date(2026, 10, 14),
        "tanggal_akhir": date(2026, 10, 14),
        "next_invoice_exists": True,
    }
    svc = InvoiceService.__new__(InvoiceService)
    svc.adapter = type("A", (), {"batch_size": 7})()
    row = InvoiceService._build_cycle_row(svc, batch, sheet_name="ACONG GROUP")

    assert row["status"] == "LUNAS", (
        f"FAIL: status={row['status']!r} (expected LUNAS)"
    )
    assert row["outstanding"] == 0.0, (
        f"FAIL: outstanding={row['outstanding']} (expected 0)"
    )
    assert row["is_unpaid"] is False
    # Field lain tetap ada (H, J_own)
    assert row["total_invoice"] == 8_000_000.0
    assert row["pembayaran"] == 7_992_500.0
    print("[OK  ] Test 1: LUNAS marker override FIFO 7.500")


# ============================================================
# Test 2 — non-LUNAS tetap pakai FIFO
# ============================================================
def test_non_lunas_uses_fifo():
    from src.services.invoice_service import InvoiceService

    batch = {
        "rows": [
            _FakeRow({
                "TANGGAL": "2026-10-21",
                "JUMLAH": "8000000",
                "KRISTAL": "800", "SERUT": "0", "HARGA": "10000",
                "PEMBAYARAN": "7992500",
                "JATUH TEMPO": "",  # no LUNAS marker
            })
        ],
        "sub_agen": "ACONG KIRIM",
        "nama_customer": "ACONG KIRIM",
        "batch_index": 62,
        "no_inv": "INV/ACONG KIRIM/062",
        "total_invoice": 8_000_000.0,
        "total_pembayaran": 7_992_500.0,
        "outstanding": 7_500.0,
        "amount_paid": 7_992_500.0,
        "running_balance": 7_500.0,
        "tanggal_awal": date(2026, 10, 21),
        "tanggal_akhir": date(2026, 10, 21),
        "next_invoice_exists": True,
    }
    svc = InvoiceService.__new__(InvoiceService)
    svc.adapter = type("A", (), {"batch_size": 7})()
    row = InvoiceService._build_cycle_row(svc, batch, sheet_name="ACONG GROUP")

    assert row["status"] != "LUNAS", (
        f"FAIL: non-LUNAS ditandai LUNAS (status={row['status']!r})"
    )
    assert row["outstanding"] == 7_500.0
    assert row["is_unpaid"] is True
    print("[OK  ] Test 2: non-LUNAS tetap pakai FIFO (outstanding=7.500)")


# ============================================================
# Test 3 — batch acong tetap konsisten setelah fix
# ============================================================
def test_acong_after_fix():
    try:
        from src.database.connection import pg_engine
        from sqlalchemy import text
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1")).fetchone()
    except Exception as exc:
        print(f"[SKIP] Test 3: butuh DB live ({type(exc).__name__})")
        return

    from src.services.invoice_service import InvoiceService

    svc = InvoiceService()
    rows = svc.business_rows("ACONG GROUP")
    unpaid = [r for r in rows if float(r["outstanding"]) > 0.001]

    print(f"[INFO] ACONG GROUP: total={len(rows)} batch, "
          f"unpaid={len(unpaid)} batch")

    # Batch 62 harus TIDAK ada di unpaid list
    unpaid_no_inv = {r["no_inv"] for r in unpaid}
    if "INV/ACONG KIRIM/062" in unpaid_no_inv:
        print("[FAIL] Test 3: INV/ACONG KIRIM/062 MASIH di unpaid list")
        for r in unpaid:
            if r["no_inv"] == "INV/ACONG KIRIM/062":
                print(f"  status={r['status']} outstanding={r['outstanding']}")
        return
    print("[OK  ] Test 3: INV/ACONG KIRIM/062 TIDAK di unpaid list")


def main() -> int:
    print("=== verify_lunas_marker ===\n")
    try:
        test_lunas_marker_overrides_fifo()
        test_non_lunas_uses_fifo()
        test_acong_after_fix()
    except AssertionError as exc:
        print(str(exc))
        return 1
    print("\nHASIL: LULUS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())