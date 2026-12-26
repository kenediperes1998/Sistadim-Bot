#!/usr/bin/env python3
"""Verifikasi invariant batch pasca-audit v4 (laporan_audit_3_prinsip v4).

Cek yang dijalankan (Python murni, tanpa SQL):
  [1] due_date = tanggal_selesai + termin_hari + duedate      (§E GAP-P0-4)
  [2] tidak ada duplikat batch_index per (agen, sub_agen)       (§E GAP-P1-8)
  [3] total_invoice = SUM(jumlah) via staging_master            (§E GAP-P0-4)
  [4] tidak ada batch_summary orphan (batch_id tanpa batch)     (§F F11)
  [5] batch tidak melewati batas bulan (cross-month)            (§F F14)
  [6] total_invoice > 0 tidak dianggap LUNAS                    (§F F8)

Exit 0 jika semua lulus, 1 jika ada yang gagal.

Penggunaan:
  python -m scripts.verify_batch_invariants_v4
  python -m scripts.verify_batch_invariants_v4 --agen "KEBAYORAN LAMA"
"""
from __future__ import annotations
import argparse, sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

_EPS = 1.0
_TOL_DAYS = 0


def _load_batches(agen: str | None):
    where = "WHERE b.nama_agen = :a" if agen else ""
    params = {"a": agen} if agen else {}
    with pg_engine.connect() as c:
        rows = c.execute(text(f"""
            SELECT bs.batch_id, b.nama_agen, bs.sub_agen,
                   bs.batch_index, bs.no_inv,
                   bs.total_invoice, bs.total_pembayaran,
                   bs.amount_paid, bs.outstanding, bs.running_balance,
                   bs.jatuh_tempo, bs.is_unpaid,
                   b.tanggal_mulai, b.tanggal_selesai, b.termin_hari,
                   a.termin_hari AS agen_termin,
                   a.duedate AS agen_duedate,
                   (SELECT COALESCE(SUM(transaksi._to_num(sm.jumlah)), 0)
                      FROM transaksi.staging_master sm
                     WHERE sm.batch_id = bs.batch_id) AS sum_jumlah,
                   (SELECT COALESCE(SUM(transaksi._to_num(sm.pembayaran)), 0)
                      FROM transaksi.staging_master sm
                     WHERE sm.batch_id = bs.batch_id) AS sum_pembayaran
              FROM transaksi.batch_summary bs
              JOIN transaksi.batch b ON b.batch_id = bs.batch_id
              JOIN transaksi.agen  a ON a.nama_agen = b.nama_agen
              {where}
             ORDER BY b.nama_agen, bs.sub_agen, bs.batch_index
        """), params).fetchall()
    return [dict(r._mapping) for r in rows]


def chk1_due_date(rows):
    """due_date == ts + term + duedate (COALESCE 0)."""
    fail = []
    for r in rows:
        if r["tanggal_selesai"] is None:
            continue
        exp = r["tanggal_selesai"] + timedelta(
            days=int(r["termin_hari"]) + int(r["agen_duedate"] or 0)
        )
        if r["jatuh_tempo"] != exp:
            fail.append((r["batch_id"], r["jatuh_tempo"], exp))
    return fail


def chk2_dup_batch_index(rows):
    """Tidak ada duplikat batch_index per (agen, sub_agen)."""
    groups = defaultdict(list)
    for r in rows:
        groups[(r["nama_agen"], r["sub_agen"])].append(r)
    fail = []
    for key, items in groups.items():
        seen = defaultdict(int)
        for r in items:
            seen[r["batch_index"]] += 1
        dups = {idx: n for idx, n in seen.items() if n > 1}
        if dups:
            fail.append((key, dups))
    return fail


def chk3_total_invoice(rows):
    """total_invoice == SUM(jumlah)."""
    fail = []
    for r in rows:
        if abs(float(r["total_invoice"] or 0) - float(r["sum_jumlah"] or 0)) > _EPS:
            fail.append((r["batch_id"], r["total_invoice"], r["sum_jumlah"]))
    return fail


def chk4_orphan_bs(rows):
    """Tidak ada batch_summary orphan (batch_id tanpa batch)."""
    with pg_engine.connect() as c:
        orphan = c.execute(text("""
            SELECT bs.batch_id
              FROM transaksi.batch_summary bs
              LEFT JOIN transaksi.batch b ON b.batch_id = bs.batch_id
             WHERE b.batch_id IS NULL
             LIMIT 20
        """)).fetchall()
    return [str(r[0]) for r in orphan]


def chk5_cross_month(rows):
    """Batch tidak melewati batas bulan (kecuali data quality)."""
    fail = []
    for r in rows:
        tm, ts = r["tanggal_mulai"], r["tanggal_selesai"]
        if tm and ts and tm.month != ts.month:
            fail.append((r["batch_id"], tm, ts))
    return fail


def chk6_lunas_tapi_outstanding(rows):
    """total_invoice>0 && is_unpaid=False && outstanding>1 tidak boleh."""
    fail = []
    for r in rows:
        if (float(r["total_invoice"] or 0) > _EPS
                and not r["is_unpaid"]
                and float(r["outstanding"] or 0) > _EPS):
            fail.append((r["batch_id"], r["outstanding"]))
    return fail


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--agen", default=None)
    args = p.parse_args(argv)
    rows = _load_batches(args.agen)
    print(f"[verify] total batch = {len(rows)}"
          + (f" (agen={args.agen!r})" if args.agen else ""))

    fails_total = 0
    for name, fn in (
        ("CHK1 due_date", chk1_due_date),
        ("CHK2 dup batch_index", chk2_dup_batch_index),
        ("CHK3 total_invoice", chk3_total_invoice),
        ("CHK4 orphan batch_summary", chk4_orphan_bs),
        ("CHK5 cross-month", chk5_cross_month),
        ("CHK6 lunas vs outstanding", chk6_lunas_tapi_outstanding),
    ):
        fails = fn(rows)
        status = "OK " if not fails else "FAIL"
        print(f"  [{status}] {name}: {len(fails)} failures")
        for item in fails[:5]:
            print(f"         {item}")
        fails_total += len(fails)

    print(f"\nTotal failures = {fails_total}")
    return 0 if fails_total == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())