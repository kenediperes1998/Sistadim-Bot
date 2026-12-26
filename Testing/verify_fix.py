#!/usr/bin/env python3
"""verify_fix.py — verifikasi setelah Patch 1–3 (read-only)."""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path("/home/nitesane98/Documents/Sistadim-ERP")
sys.path.insert(0, str(ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def check_signature() -> bool:
    """[1] `_run_derivation` tidak boleh punya bare `reset_overdue`."""
    src = (ROOT / "src/services/derive_worker.py").read_text()
    # `reset_overdue` tidak boleh muncul di badan `_run_derivation`.
    bad = src.count("elif reset_overdue:")
    print(f"[1] 'elif reset_overdue:' occurrences: {bad} "
          f"({'OK' if bad == 0 else 'FAIL'})")
    return bad == 0


def check_no_duplicate_loop() -> bool:
    """[2] `_materialize_batch_summary` tidak boleh punya 2 inner enumerate(batches)."""
    src = (ROOT / "src/services/derive_worker.py").read_text()
    # Cari method `_materialize_batch_summary` hingga `def ` berikutnya.
    marker = "def _materialize_batch_summary"
    start = src.find(marker)
    if start < 0:
        print("[2] method `_materialize_batch_summary` tidak ditemukan (FAIL)")
        return False
    end = src.find("\n    def ", start + len(marker))
    block = src[start:end] if end > 0 else src[start:]
    loops = block.count("for i, b in enumerate(batches):")
    # Ideal: hanya ada 1 outer loop.
    print(f"[2] enumerate(batches) loops in _materialize_batch_summary: "
          f"{loops} ({'OK' if loops == 1 else 'FAIL'})")
    return loops == 1


def check_formula_consistency(agen: str | None = None) -> int:
    """[3] Formula `bs.jatuh_tempo = tanggal_selesai + termin + overdue`."""
    q = """
        SELECT b.batch_id, b.tanggal_mulai, b.tanggal_selesai,
               b.termin_hari,
               COALESCE(a.overdue, 0) AS overdue,
               bs.jatuh_tempo
          FROM transaksi.batch b
          JOIN transaksi.batch_summary bs ON bs.batch_id = b.batch_id
          LEFT JOIN transaksi.agen a ON a.nama_agen = b.nama_agen
    """
    params = {}
    if agen:
        q += " WHERE b.nama_agen = :a"
        params["a"] = agen

    with pg_engine.connect() as c:
        rows = c.execute(text(q), params).fetchall()

    fail = 0
    for r in rows:
        base = r.tanggal_selesai or r.tanggal_mulai
        if base is None:
            continue
        exp = base + timedelta(days=int(r.termin_hari) + int(r.overdue))
        if exp != r.jatuh_tempo:
            fail += 1
            if fail <= 5:
                print(f"    FAIL {r.batch_id}: "
                      f"selesai={r.tanggal_selesai} termin={r.termin_hari} "
                      f"overdue={r.overdue} exp={exp} act={r.jatuh_tempo}")

    print(f"[3] formula check: {fail} FAIL dari {len(rows)} batch "
          f"({'OK' if fail == 0 else 'FAIL'})")
    return fail


def check_no_duplicate_batch_id() -> bool:
    """[4] `batch_summary.batch_id` harus unik per batch (PK)."""
    with pg_engine.connect() as c:
        total = c.execute(text(
            "SELECT COUNT(*) FROM transaksi.batch_summary"
        )).scalar()
        distinct = c.execute(text(
            "SELECT COUNT(DISTINCT batch_id) FROM transaksi.batch_summary"
        )).scalar()
    ok = int(total) == int(distinct)
    print(f"[4] batch_summary: total={total} distinct={distinct} "
          f"({'OK' if ok else 'FAIL'})")
    return ok


def check_no_inv_unique() -> bool:
    """[5] `batch_summary.no_inv` harus unik per (sub_agen, batch_index)."""
    with pg_engine.connect() as c:
        dup = c.execute(text("""
            SELECT sub_agen, batch_index, COUNT(*) AS n
              FROM transaksi.batch_summary
             GROUP BY sub_agen, batch_index
            HAVING COUNT(*) > 1
             LIMIT 5
        """)).fetchall()
    ok = len(dup) == 0
    if not ok:
        for r in dup:
            print(f"    DUP: sub_agen={r.sub_agen} idx={r.batch_index} n={r.n}")
    print(f"[5] no_inv uniqueness: {'OK' if ok else 'FAIL'}")
    return ok


def main() -> int:
    print("=" * 60)
    print("VERIFIKASI PATCH derivasi + materialisasi batch_summary")
    print("=" * 60)

    ok = True
    ok &= check_signature()
    ok &= check_no_duplicate_loop()
    fail = check_formula_consistency(agen=None)
    ok &= (fail == 0)
    ok &= check_no_duplicate_batch_id()
    ok &= check_no_inv_unique()

    print("=" * 60)
    if not ok:
        print("EXIT 1 — ada kegagalan.")
        return 1
    print("EXIT 0 — semua verifikasi lulus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())