#!/usr/bin/env python3
"""Diagnostik — mengapa resolve_agen_or_customer gagal untuk target tertentu.

Jalankan:
    python -m scripts.diagnose_request01_customer
    python -m scripts.diagnose_request01_customer "menceng 4"
"""
from __future__ import annotations

import sys

from sqlalchemy import text

from src.database.connection import pg_engine
from src.services.invoice_service import InvoiceService


def _dump(label: str, rows) -> None:
    print(f"\n{label}: {len(rows)} baris")
    for r in rows:
        print(f"  {r}")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    target = argv[0].strip() if argv else "menceng 4"
    low = target.lower()

    print("=" * 60)
    print(f"Diagnostik customer lookup — target = {target!r}")
    print("=" * 60)

    # ----- 1. Sheet names -----
    svc = InvoiceService()
    try:
        sheets = svc.list_sheets()
    except Exception as exc:
        print(f"[ERROR] list_sheets(): {type(exc).__name__}: {exc}")
        return 2
    print(f"\n[1] list_sheets() = {len(sheets)} agen")
    exact   = [s for s in sheets if s.lower() == low]
    partial = [s for s in sheets if low in s.lower()]
    print(f"    exact match  : {exact}")
    print(f"    partial match: {partial}")

    # ----- 2. Exact customer matches -----
    with pg_engine.connect() as conn:
        exact_rows = conn.execute(text("""
            SELECT nama_agen, COUNT(*) AS n
              FROM transaksi.staging_master
             WHERE LOWER(TRIM(nama_customer)) = LOWER(TRIM(:t))
             GROUP BY nama_agen
             ORDER BY nama_agen
        """), {"t": target}).fetchall()
        _dump("[2] DB: exact customer match (per agen)", exact_rows)

        # ----- 3. Any customer containing "menceng" (broader) -----
        broad = conn.execute(text("""
            SELECT nama_agen, nama_customer, COUNT(*) AS n
              FROM transaksi.staging_master
             WHERE LOWER(nama_customer) LIKE LOWER(:pat)
             GROUP BY nama_agen, nama_customer
             ORDER BY nama_agen, nama_customer
             LIMIT 30
        """), {"pat": f"%{low}%"}).fetchall()
        _dump(f"[3] DB: LIKE '%{low}%' customer (maks 30)", broad)

        # ----- 4. Top-level: agen yang match = RAWA BOKOR? -----
        rawa = conn.execute(text("""
            SELECT DISTINCT nama_agen
              FROM transaksi.staging_master
             WHERE LOWER(nama_agen) LIKE '%rawa%'
        """)).fetchall()
        _dump("[4] DB: agen mirip 'rawa'", rawa)

        # ----- 5. Customer list untuk RAWA BOKOR (jika ada) -----
        rawa_name = rawa[0][0] if rawa else None
        if rawa_name:
            cust = conn.execute(text("""
                SELECT DISTINCT nama_customer
                  FROM transaksi.staging_master
                 WHERE nama_agen = :a
                   AND nama_customer IS NOT NULL
                   AND nama_customer <> ''
                 ORDER BY nama_customer
            """), {"a": rawa_name}).fetchall()
            _dump(f"[5] DB: customer untuk agen {rawa_name!r}", cust)

    # ----- 6. Hasil resolver -----
    try:
        agen, sub = svc.resolve_agen_or_customer(target)
        print(f"\n[6] resolve_agen_or_customer({target!r}) = "
              f"({agen!r}, {sub!r})")
    except Exception as exc:
        print(f"\n[6] resolve_agen_or_customer RAISED: "
              f"{type(exc).__name__}: {exc}")

    print("\n" + "=" * 60)
    print("INTERPRETASI:")
    print("  * [2] = 0 DAN [3] = 0 → data tidak ada di DB test env.")
    print("  * [2] > 1 baris         → multi-agen; resolver perlu di-fix.")
    print("  * [6] RAISED            → exception tertelan; lihat traceback.")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())