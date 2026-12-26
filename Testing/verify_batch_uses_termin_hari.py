#!/usr/bin/env python3
"""scripts/verify_batch_uses_termin_hari.py

Verifikasi bahwa batch size = `termin_hari` (bukan selalu 7).

Kontrak (per Informasi_Request01.txt poin 1 & 2):
    "Acuan jumlah data dalam batch adalah database
     `transaksi.agen.termin_hari` (wajib membaca data dari
     `transaksi.agen.termin_hari`)."

Jalankan:
    python -m scripts.verify_batch_uses_termin_hari
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.services.derivasi import (  # noqa: E402
    DerivedAgen, derive_batch_records, derive_staging_rows,
)


def _row(master_id: int, tgl: date, jumlah: float) -> dict:
    return {
        "master_id": master_id,
        "tanggal": tgl.isoformat(),
        "nama_agen": "TEST",
        "nama_customer": "CUST",
        "kristal": "1", "serut": "0",
        "harga": str(jumlah), "jumlah": str(jumlah),
        "total_invoice": None, "jatuh_tempo": None,
        "status_invoice": None, "pembayaran": None,
        "piutang_berjalan": None,
        "debit": None, "kredit": None, "saldo": None,
        "pengiriman": None, "komisi": None, "catatan": None,
    }


def _agen(hari: int) -> DerivedAgen:
    return DerivedAgen("TEST", hari, f"{hari} hari")


def _run_case(term_hari: int, n_tx: int) -> list[int]:
    base = date(2026, 1, 1)
    raw = [_row(i + 1, base + timedelta(days=i), 1_000_000)
           for i in range(n_tx)]
    normalized = derive_staging_rows(raw)
    staging = {"TEST": normalized}
    batches = derive_batch_records(staging, {"TEST": _agen(term_hari)})
    return [len(b.rows) for b in batches]


def main() -> int:
    print("=== verify_batch_uses_termin_hari ===\n")
    fail = 0

    cases: list[tuple[int, int, list[int]]] = [
        (7,  14, [7, 7]),
        (14, 28, [14, 14]),
        (30, 30, [30]),
        (14, 20, [14, 6]),
        (3,  10, [3, 3, 3, 1]),
        (15, 15, [15]),
        (7,   0, []),
    ]
    for term, n_tx, expected in cases:
        sizes = _run_case(term, n_tx)
        ok = sizes == expected
        mark = "OK  " if ok else "FAIL"
        print(f"[{mark}] term={term:>2}, tx={n_tx:>3} → "
              f"sizes={sizes} expected={expected}")
        if not ok:
            fail += 1

    # Verifikasi: hasil TIDAK konstan 7 untuk term != 7.
    if _run_case(14, 14) == [14]:
        print("[OK  ] term=14 menghasilkan batch=14 (BUKAN 7)")
    else:
        print("[FAIL] term=14 tidak menghasilkan 14 — batch dipaksa 7?")
        fail += 1

    # Verifikasi: hasil TIDAK konstan 7 untuk term=30.
    if _run_case(30, 30) == [30]:
        print("[OK  ] term=30 menghasilkan batch=30 (BUKAN 7)")
    else:
        print("[FAIL] term=30 tidak menghasilkan 30 — batch dipaksa 7?")
        fail += 1

    print()
    if fail:
        print(f"HASIL: {fail} FAIL — batch TIDAK sesuai termin_hari.")
        return 1
    print("HASIL: LULUS — batch size = termin_hari (bukan selalu 7).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())