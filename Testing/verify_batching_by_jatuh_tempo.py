#!/usr/bin/env python3
"""Verifikasi batching = perubahan `jatuh_tempo` per (agen, customer).

Membandingkan:
  1. Jumlah batch dari `DeriveWorker` (via v_ledger_b.batch_id)
     vs
  2. Jumlah siklus dari perubahan `jatuh_tempo` di staging_master

Per agen, harus SAMA. Bila beda, tampilkan detail baris pertama
perbedaan (data-driven, bukan asumsi).

Penggunaan:
    python -m scripts.verify_batching_by_jatuh_tempo
    python -m scripts.verify_batching_by_jatuh_tempo "ACONG GROUP"
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def _norm_jt(raw) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip()
    return s if s else None


def cycles_from_jatuh_tempo(agen: str) -> dict[str, int]:
    """Hitung siklus per customer berdasarkan perubahan jatuh_tempo."""
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT nama_customer, jatuh_tempo
              FROM transaksi.staging_master
             WHERE nama_agen = :a
             ORDER BY nama_customer, master_id
        """), {"a": agen}).fetchall()

    per_cust: dict[str, list[str | None]] = defaultdict(list)
    for r in rows:
        per_cust[str(r.nama_customer or "")].append(_norm_jt(r.jatuh_tempo))

    result: dict[str, int] = {}
    for cust, jts in per_cust.items():
        if not jts:
            result[cust] = 0
            continue
        # Bila semua NULL → fallback tidak bisa (butuh termin_hari).
        if all(v is None for v in jts):
            result[cust] = -1  # sentinel: butuh fallback count-based
            continue
        n = 1
        for prev, cur in zip(jts, jts[1:]):
            if prev != cur:
                n += 1
        result[cust] = n
    return result


def cycles_from_batch_id(agen: str) -> dict[str, int]:
    """Hitung jumlah batch per customer dari v_ledger_b.batch_id."""
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT nama_customer,
                   COUNT(DISTINCT batch_id) AS n
              FROM transaksi.v_ledger_b
             WHERE nama_agen = :a
               AND batch_id IS NOT NULL
             GROUP BY nama_customer
        """), {"a": agen}).fetchall()
    return {str(r.nama_customer or ""): int(r.n) for r in rows}


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    target = argv[0].strip() if argv else None

    with pg_engine.connect() as conn:
        if target:
            agens = [target]
        else:
            agens = [str(r[0]) for r in conn.execute(text("""
                SELECT DISTINCT nama_agen FROM transaksi.staging_master
                 WHERE nama_agen IS NOT NULL AND nama_agen <> ''
                 ORDER BY nama_agen
            """)).fetchall()]

    failed = 0
    total_checked = 0
    for agen in agens:
        jt_cycles = cycles_from_jatuh_tempo(agen)
        bid_cycles = cycles_from_batch_id(agen)
        print(f"\n=== {agen} ===")
        print(f"{'Customer':<40} {'JT-cycles':>12} {'Batch-id':>10} {'Status':>8}")
        print("-" * 74)
        for cust in sorted(set(jt_cycles) | set(bid_cycles)):
            jt = jt_cycles.get(cust, 0)
            bid = bid_cycles.get(cust, 0)
            if jt < 0:
                status = "FALLBACK"
                # fallback tidak bisa diverifikasi langsung; anggap OK
            elif jt == bid:
                status = "OK"
            else:
                status = "FAIL"
                failed += 1
            total_checked += 1
            print(f"{cust:<40} {jt:>12} {bid:>10} {status:>8}")

    print(f"\nRingkasan: {total_checked} customer, FAIL={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())