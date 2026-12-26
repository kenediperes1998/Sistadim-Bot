#!/usr/bin/env python3
"""diagnose_due_date.py — tampilkan formula & sampel mismatch due_date.

Membantu memastikan file `derive_worker.py` di disk memakai formula
BARU (`tanggal_selesai + termin_hari + duedate`) atau LAMA
(`tanggal_mulai + termin_hari + overdue`).

Jalankan: python -m scripts.diagnose_due_date
"""
from __future__ import annotations
import inspect, sys
from datetime import timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine
from src.services.derive_worker import DeriveWorker


def _check_source() -> None:
    src = inspect.getsource(DeriveWorker._materialize_batch_summary)
    print("=" * 70)
    print("[1] Formula di `_materialize_batch_summary` (disk)")
    print("=" * 70)
    uses_old = (
        "tanggal_mulai + timedelta" in src
        or ("int(overdue" in src and "duedate_eff" not in src)
    )
    uses_new = (
        "tanggal_selesai or b.tanggal_mulai" in src
        and "duedate_eff" in src
    )
    if uses_new and not uses_old:
        print("  OK : formula BARU (tanggal_selesai + termin + duedate)")
    elif uses_old:
        print("  BUG: formula LAMA terdeteksi (tanggal_mulai atau overdue).")
        print("       Terapkan Patch 2 di derive_worker.py.")
    else:
        print("  UNKNOWN — tampilkan blok sumber relevan:")
        for line in src.splitlines():
            if any(k in line for k in ("jt =", "base_date =",
                                       "duedate", "overdue", "timedelta")):
                print("   ", line)


def _check_mismatch(limit: int = 10) -> None:
    print()
    print("=" * 70)
    print("[2] Sampel mismatch: batch_summary.jatuh_tempo vs formula")
    print("=" * 70)
    with pg_engine.connect() as c:
        rows = c.execute(text("""
            SELECT bs.batch_id, bs.jatuh_tempo,
                   b.tanggal_mulai, b.tanggal_selesai, b.termin_hari,
                   a.duedate, a.overdue
              FROM transaksi.batch_summary bs
              JOIN transaksi.batch b ON b.batch_id = bs.batch_id
              JOIN transaksi.agen  a ON a.nama_agen = b.nama_agen
        """)).fetchall()

    new_mismatch = 0
    old_mismatch = 0
    for r in rows:
        m = dict(r._mapping)
        ts, tm = m["tanggal_selesai"], m["tanggal_mulai"]
        term = int(m["termin_hari"] or 0)
        due  = int(m["duedate"] or 0)
        ovd  = int(m["overdue"] or 0)
        if ts is None:
            continue
        expected_new = ts + timedelta(days=term + due)
        expected_old = (tm or ts) + timedelta(days=term + ovd)
        if m["jatuh_tempo"] != expected_new:
            new_mismatch += 1
        if m["jatuh_tempo"] != expected_old:
            old_mismatch += 1

    print(f"  Total baris        : {len(rows)}")
    print(f"  Mismatch vs NEW    : {new_mismatch}")
    print(f"  Mismatch vs OLD    : {old_mismatch}")
    if new_mismatch > 0 and old_mismatch == 0:
        print("  → Data saat ini dihitung dengan formula LAMA. "
              "Patch 2 + re-derive wajib.")
    elif new_mismatch == 0:
        print("  → Data sudah sesuai formula BARU.")

    # sample 5
    shown = 0
    for r in rows:
        m = dict(r._mapping)
        ts = m["tanggal_selesai"]
        if ts is None:
            continue
        term = int(m["termin_hari"] or 0)
        due  = int(m["duedate"] or 0)
        exp = ts + timedelta(days=term + due)
        if m["jatuh_tempo"] != exp and shown < 5:
            shown += 1
            print(
                f"  {m['batch_id']}: got={m['jatuh_tempo']} "
                f"exp={exp} (ts={ts} term={term} duedate={due})"
            )


def main() -> int:
    _check_source()
    _check_mismatch()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())