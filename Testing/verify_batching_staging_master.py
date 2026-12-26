#!/usr/bin/env python3
"""verify_batching_staging_master.py

Verifikasi bahwa `staging_master.batch_id` konsisten dengan
`_is_cycle_boundary` (boundary = `total_invoice > 0` OR perubahan
`jatuh_tempo`) ATAU fallback count-based ketika boundary=0.

[FIX-VERIFY-FALLBACK-AWARE]
    Versi lama salah menandai FAIL untuk customer dengan boundary=0
    padahal batch>0 (TEBET: 1125 rows, tanggal=NULL → jatuh_tempo NULL
    semua → boundary=0, tapi derive fallback count-based → 164 batch).
    Perilaku ini SAH (dari `derive_batch_records`). Script sekarang
    menganggapnya OK dengan status "FALLBACK" — bukan FAIL.

Penggunaan:
    python -m scripts.verify_batching_staging_master "ACONG GROUP"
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
from src.services.derivasi import parse_number


def _jt_key(raw):
    if raw is None:
        return None
    s = str(raw).strip()
    return s if s else None


def compute_expected_cycles(agen: str) -> dict[str, dict]:
    """Hitung expected batch per customer.

    Return dict[customer] = {
        "boundaries": int,        # jumlah boundary (total_invoice>0 atau JT change)
        "fallback": bool,         # True bila boundary=0 → count-based aktif
        "termin_hari": int,       # untuk hitung expected batch di fallback
        "expected_batch": int,    # expected dari boundary ATAU fallback
    }.
    """
    with pg_engine.connect() as conn:
        # termin_hari per agen (dari transaksi.agen)
        row = conn.execute(text("""
            SELECT termin_hari FROM transaksi.agen WHERE nama_agen = :a
        """), {"a": agen}).fetchone()
        term = int(row.termin_hari) if row and row.termin_hari else 7

        rows = conn.execute(text("""
            SELECT master_id, nama_customer, total_invoice, jatuh_tempo
              FROM transaksi.staging_master
             WHERE nama_agen = :a
             ORDER BY nama_customer, master_id
        """), {"a": agen}).fetchall()

    per_cust: dict[str, list] = defaultdict(list)
    for r in rows:
        per_cust[str(r.nama_customer or "")].append(r)

    out: dict[str, dict] = {}
    for cust, cust_rows in per_cust.items():
        n_boundary = 0
        for idx, r in enumerate(cust_rows):
            ti = parse_number(r.total_invoice)
            boundary = ti is not None and ti > 0
            if not boundary and idx + 1 < len(cust_rows):
                cur = _jt_key(r.jatuh_tempo)
                nxt = _jt_key(cust_rows[idx + 1].jatuh_tempo)
                if (cur is not None or nxt is not None) and cur != nxt:
                    boundary = True
            if boundary:
                n_boundary += 1

        n_rows = len(cust_rows)
        if n_boundary == 0 and n_rows > 0:
            # Fallback count-based: setiap termin_hari baris = 1 batch
            expected = (n_rows + term - 1) // term
            out[cust] = {
                "boundaries": 0, "fallback": True,
                "termin_hari": term, "expected_batch": expected,
            }
        else:
            # Boundary-based: jumlah batch = boundaries (closing rows)
            # + sisa batch jika baris terakhir bukan boundary.
            last_is_boundary = False
            if cust_rows:
                last_r = cust_rows[-1]
                ti = parse_number(last_r.total_invoice)
                last_is_boundary = (ti is not None and ti > 0)
            expected = n_boundary + (0 if last_is_boundary else 1)
            out[cust] = {
                "boundaries": n_boundary, "fallback": False,
                "termin_hari": term, "expected_batch": expected,
            }
    return out


def actual_cycles_staging(agen: str) -> dict[str, int]:
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT nama_customer, COUNT(DISTINCT batch_id) AS n
              FROM transaksi.staging_master
             WHERE nama_agen = :a AND batch_id IS NOT NULL
             GROUP BY nama_customer
        """), {"a": agen}).fetchall()
    return {str(r.nama_customer or ""): int(r.n) for r in rows}


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    if not argv:
        print("Usage: python -m scripts.verify_batching_staging_master <AGEN>")
        return 2
    agen = argv[0].strip()

    expected = compute_expected_cycles(agen)
    actual = actual_cycles_staging(agen)

    print(f"\n=== {agen} (sumber: staging_master.batch_id) ===")
    print(f"{'Customer':<32} {'Boundary':>9} {'Expected':>10} {'Actual':>8} "
          f"{'Diff':>6} {'Status':>10}")
    print("-" * 80)
    failed = 0
    for cust in sorted(set(expected) | set(actual)):
        e = expected.get(cust)
        a = actual.get(cust, 0)
        if e is None:
            # Customer ada di DB tapi tidak di expected (mis. filter tanggal)
            print(f"{cust:<32} {'?':>9} {'?':>10} {a:>8} {'?':>6} {'SKIP':>10}")
            continue
        exp = e["expected_batch"]
        diff = abs(exp - a)
        if e["fallback"]:
            # Fallback count-based: toleransi 1 (rounding)
            status = "FALLBACK-OK" if diff <= 1 else "FALLBACK-FAIL"
            if diff > 1:
                failed += 1
        else:
            # Boundary-based: toleransi 1 (sisa batch)
            status = "OK" if diff <= 1 else "FAIL"
            if diff > 1:
                failed += 1
        print(f"{cust:<32} {e['boundaries']:>9} {exp:>10} {a:>8} "
              f"{diff:>6} {status:>10}")

    print(f"\nRingkasan: FAIL={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())