#!/usr/bin/env python3
"""diagnose_batch_summary_formula.py — konfirmasi bahwa
batch_summary.jatuh_tempo = tanggal_selesai + termin_hari + overdue (A.4).

Keluaran yang diharapkan setelah patch Diterapkan dan re-derive:
  - total_fail = 0
  - last_fail  = 0
  - non_last_fail = 0

Sebelum patch (inner loop bug aktif):
  - last_fail  = 0   (batch terakhir per customer direfresh)
  - non_last_fail = N (batch lain stale)
"""
from __future__ import annotations

import sys
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def main() -> int:
    with pg_engine.connect() as c:
        rows = c.execute(text("""
            SELECT b.batch_id, b.nama_agen, b.nama_customer, b.seq,
                   b.termin_hari, b.tanggal_mulai, b.tanggal_selesai,
                   COALESCE(a.overdue, 0) AS overdue,
                   bs.jatuh_tempo
              FROM transaksi.batch b
              JOIN transaksi.batch_summary bs ON bs.batch_id = b.batch_id
              LEFT JOIN transaksi.agen a ON a.nama_agen = b.nama_agen
             ORDER BY b.nama_agen, b.nama_customer, b.seq
        """)).fetchall()

    print(f"[diag] total batches = {len(rows)}")
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        m = dict(r._mapping)
        groups[(m["nama_agen"], m["nama_customer"])].append(m)

    print(f"[diag] distinct (agen, customer) groups = {len(groups)}")

    total_fail = 0
    last_fail = 0
    non_last_fail = 0
    sample_shown = 0
    for (agen, cust), batch_list in groups.items():
        max_seq = max((b["seq"] or 0) for b in batch_list)
        for b in batch_list:
            base = b["tanggal_selesai"] or b["tanggal_mulai"]
            if base is None:
                continue
            expected = base + timedelta(
                days=int(b["termin_hari"]) + int(b["overdue"] or 0)
            )
            actual = b["jatuh_tempo"]
            if expected == actual:
                continue
            total_fail += 1
            is_last = (b["seq"] or 0) == max_seq
            if is_last:
                last_fail += 1
            else:
                non_last_fail += 1
            if sample_shown < 8:
                sample_shown += 1
                print(
                    f"  FAIL batch={b['batch_id']} "
                    f"selesai={b['tanggal_selesai']} "
                    f"termin={b['termin_hari']} "
                    f"overdue={b['overdue']} "
                    f"expected={expected} actual={actual} "
                    f"is_last={is_last}"
                )

    print(f"[diag] total_fail     = {total_fail}")
    print(f"[diag] last_fail      = {last_fail}")
    print(f"[diag] non_last_fail  = {non_last_fail}")

    if total_fail == 0:
        print("\nEXIT 0 — semua batch sesuai formula A.4.")
        return 0
    if last_fail == 0 and non_last_fail > 0:
        print(
            "\nEXIT 1 — pola 'only last batch passes' terdeteksi.\n"
            "Root cause: inner-loop shadow di "
            "DeriveWorker._materialize_batch_summary(). "
            "Terapkan patch pada src/services/derive_worker.py lalu jalankan "
            "`python -m scripts.fix_rebatch_all_agen --commit`."
        )
        return 1
    print(
        "\nEXIT 2 — pola FAIL tidak konsisten dengan inner-loop shadow. "
        "Periksa kesesuaian `transaksi.batch.tanggal_selesai` vs "
        "`DerivedBatch.tanggal_selesai`, dan `agen.overdue`."
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())