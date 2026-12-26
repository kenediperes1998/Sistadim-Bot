#!/usr/bin/env python3
"""diagnose_pattern_b.py — diagnosis 15 CHECK11 Pattern B failures."""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


AGENS = ("KEBAYORAN LAMA", "KEMANGGISAN LAMA")


def main() -> int:
    with pg_engine.connect() as c:
        print("=" * 72)
        print("SNAPSHOT PER-AGEN")
        print("=" * 72)
        for agen in AGENS:
            print(f"\n[{agen}]")
            n_staging = c.execute(text(
                "SELECT COUNT(*) FROM transaksi.staging_master "
                "WHERE nama_agen = :a"
            ), {"a": agen}).scalar()
            n_staging_null_ts = c.execute(text(
                "SELECT COUNT(*) FROM transaksi.staging_master "
                "WHERE nama_agen = :a AND tanggal IS NULL"
            ), {"a": agen}).scalar()
            n_batch = c.execute(text(
                "SELECT COUNT(*) FROM transaksi.batch WHERE nama_agen = :a"
            ), {"a": agen}).scalar()
            n_batch_summary_join = c.execute(text(
                "SELECT COUNT(*) FROM transaksi.batch_summary bs "
                "JOIN transaksi.batch b ON b.batch_id = bs.batch_id "
                "WHERE b.nama_agen = :a"
            ), {"a": agen}).scalar()
            n_distinct_bid_staging = c.execute(text(
                "SELECT COUNT(DISTINCT batch_id) FROM transaksi.staging_master "
                "WHERE nama_agen = :a AND batch_id IS NOT NULL"
            ), {"a": agen}).scalar()
            n_staging_bid_missing_bs = c.execute(text(
                "SELECT COUNT(DISTINCT sm.batch_id) "
                "FROM transaksi.staging_master sm "
                "LEFT JOIN transaksi.batch_summary bs "
                "       ON bs.batch_id = sm.batch_id "
                "WHERE sm.nama_agen = :a "
                "  AND sm.batch_id IS NOT NULL "
                "  AND bs.batch_id IS NULL"
            ), {"a": agen}).scalar()
            deriv_state = c.execute(text(
                "SELECT status, derived_revision, updated_at "
                "FROM transaksi.derivasi_state WHERE scope = :s"
            ), {"s": f"agen:{agen}"}).fetchone()

            print(f"  staging_master rows       : {n_staging}")
            print(f"  staging_master tgl NULL   : {n_staging_null_ts}")
            print(f"  batch rows                : {n_batch}")
            print(f"  batch_summary JOIN batch  : {n_batch_summary_join}")
            print(f"  distinct batch_id staging : {n_distinct_bid_staging}")
            print(f"  staging.batch_id ∉ bs     : {n_staging_bid_missing_bs}")
            print(f"  derivasi_state            : "
                  f"{dict(deriv_state._mapping) if deriv_state else '(tidak ada)'}")

            print(f"  sample staging.batch_id   :")
            for row in c.execute(text(
                "SELECT DISTINCT batch_id FROM transaksi.staging_master "
                "WHERE nama_agen = :a AND batch_id IS NOT NULL "
                "ORDER BY batch_id LIMIT 3"
            ), {"a": agen}).fetchall():
                print(f"    {row[0]!r}")

            print(f"  sample batch.batch_id     :")
            for row in c.execute(text(
                "SELECT batch_id FROM transaksi.batch WHERE nama_agen = :a "
                "ORDER BY batch_id LIMIT 3"
            ), {"a": agen}).fetchall():
                print(f"    {row[0]!r}")

            print(f"  sample bs.batch_id        :")
            for row in c.execute(text(
                "SELECT bs.batch_id FROM transaksi.batch_summary bs "
                "JOIN transaksi.batch b ON b.batch_id = bs.batch_id "
                "WHERE b.nama_agen = :a ORDER BY bs.batch_id LIMIT 3"
            ), {"a": agen}).fetchall():
                print(f"    {row[0]!r}")

        print()
        print("=" * 72)
        print("GLOBAL ORPHAN SUMMARY")
        print("=" * 72)
        orphan = c.execute(text("""
            SELECT b.nama_agen, COUNT(*) AS n_missing
              FROM transaksi.batch b
              LEFT JOIN transaksi.batch_summary bs
                     ON bs.batch_id = b.batch_id
             WHERE bs.batch_id IS NULL
             GROUP BY b.nama_agen
             ORDER BY n_missing DESC
        """)).fetchall()
        total = 0
        for row in orphan:
            print(f"  {row[0]:30s} missing_from_batch_summary = {row[1]}")
            total += int(row[1])
        print(f"\n  TOTAL batches tanpa batch_summary = {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())