#!/usr/bin/env python3
"""Verifikasi FIFO strict di `transaksi.batch_summary`.

Invariants per sub_agen (batches diurutkan batch_index asc), setelah
menyaring batch kosong (total_invoice <= EPS):

  I1. Setelah pool habis (paid=0 pada batch real), TIDAK boleh ada batch
      real berikutnya dengan paid > 0.

  I2. Batch real yang lunas (out <= EPS) harus older-dulu: tidak boleh ada
      batch real yang LEBIH TUA masih outstanding.

  I3. SUM(amount_paid) == min(pool, SUM(total_invoice)).

  I4. SUM(outstanding) == Σ(invoice) − Σ(amount_paid) (batch terakhir
      boleh negatif bila overpaid).

[FIX-SKIP-EMPTY]
    I1 dan I2 sebelumnya memproses batch kosong (total_invoice=0) sebagai
    "lunas" karena outstanding-nya 0. Itu false positive — batch kosong
    bukan invoice, tidak boleh ikut perbandingan FIFO. Perbaikan: saring
    `total_invoice > _EPS` sebelum evaluasi I1/I2. I3/I4 tidak terpengaruh
    (batch kosong berkontribusi 0 pada semua sisi).

[FIX-AMBIGUOUS-PARAMETER]
    Sebelumnya `WHERE (:ag IS NULL OR ...)`. Saat `ag=None`, psycopg3
    mengangkat AmbiguousParameter. Perbaikan: dua query terpisah.
"""
from __future__ import annotations

import argparse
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

_EPS = 0.01


def _load(agen_filter: str | None) -> dict:
    if agen_filter:
        sql = """
            SELECT b.nama_agen, bs.sub_agen, bs.batch_index, bs.no_inv,
                   bs.total_invoice, bs.total_pembayaran,
                   bs.amount_paid, bs.outstanding
              FROM transaksi.batch_summary bs
              JOIN transaksi.batch b ON b.batch_id = bs.batch_id
             WHERE b.nama_agen = :ag
             ORDER BY b.nama_agen, bs.sub_agen, bs.batch_index
        """
        params = {"ag": agen_filter}
    else:
        sql = """
            SELECT b.nama_agen, bs.sub_agen, bs.batch_index, bs.no_inv,
                   bs.total_invoice, bs.total_pembayaran,
                   bs.amount_paid, bs.outstanding
              FROM transaksi.batch_summary bs
              JOIN transaksi.batch b ON b.batch_id = bs.batch_id
             ORDER BY b.nama_agen, bs.sub_agen, bs.batch_index
        """
        params = {}

    with pg_engine.connect() as c:
        rows = c.execute(text(sql), params).fetchall()

    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        groups[(str(r[0]), str(r[1] or ""))].append({
            "idx":  int(r[2] or 0),
            "inv":  float(r[4] or 0.0),
            "pay":  float(r[5] or 0.0),
            "paid": float(r[6] or 0.0),
            "out":  float(r[7] or 0.0),
        })
    for k in groups:
        groups[k].sort(key=lambda x: x["idx"])
    return groups


def _I1(batches) -> list[tuple[int, int]]:
    real = [b for b in batches if b["inv"] > _EPS]
    viol = []
    for i, b in enumerate(real):
        if b["paid"] > _EPS:
            continue
        for j in range(i + 1, len(real)):
            if real[j]["paid"] > _EPS:
                viol.append((b["idx"], real[j]["idx"]))
    return viol


def _I2(batches) -> list[tuple[int, int]]:
    real = [b for b in batches if b["inv"] > _EPS]
    viol = []
    for i, b in enumerate(real):
        if b["out"] > _EPS:
            continue
        for j in range(0, i):
            if real[j]["out"] > _EPS:
                viol.append((real[j]["idx"], b["idx"]))
                break
    return viol


def _I3_I4(batches) -> tuple[bool, str, bool, str]:
    inv = sum(b["inv"] for b in batches)
    pay = sum(b["pay"] for b in batches)
    paid = sum(b["paid"] for b in batches)
    out = sum(b["out"] for b in batches)

    expected_paid = min(pay, inv)
    ok3 = abs(paid - expected_paid) <= 1.0
    msg3 = f"paid={paid:,.0f} expected={expected_paid:,.0f}"

    expected_out = -(pay - inv) if pay > inv else inv - pay
    ok4 = abs(out - expected_out) <= 1.0
    msg4 = f"out={out:,.0f} expected={expected_out:,.0f}"

    return ok3, msg3, ok4, msg4


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("agen", nargs="?", default=None)
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    groups = _load(args.agen)
    if not groups:
        print(f"Tidak ada data"
              f"{f' untuk agen {args.agen!r}' if args.agen else ''}.")
        return 1

    fails = 0
    for (ag, sa), batches in sorted(groups.items()):
        v1 = _I1(batches)
        v2 = _I2(batches)
        ok3, m3, ok4, m4 = _I3_I4(batches)
        status = "OK" if not (v1 or v2 or not ok3 or not ok4) else "FAIL"
        if status == "FAIL":
            fails += 1
        if args.verbose or status == "FAIL":
            n_real = sum(1 for b in batches if b["inv"] > _EPS)
            n_empty = len(batches) - n_real
            print(f"\n[{status}] {ag} / {sa!r}  batches={len(batches)} "
                  f"(real={n_real}, empty={n_empty})")
            if v1:
                print(f"  I1: younger paid setelah pool habis: {v1[:3]}")
            if v2:
                print(f"  I2: older unpaid dilewati: {v2[:3]}")
            if not ok3:
                print(f"  I3: {m3}")
            if not ok4:
                print(f"  I4: {m4}")

    print(f"\n=== {len(groups)} grup diperiksa; {fails} FAIL ===")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())