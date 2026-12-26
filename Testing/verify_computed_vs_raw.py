#!/usr/bin/env python3
"""Verifikasi: computed `total_invoice` dan `piutang_berjalan` HARUS
sama dengan nilai raw `staging_master.total_invoice` dan
`staging_master.piutang_berjalan` (sesuai klarifikasi user:
"PIUTANG PER INVOICE = total_invoice di staging_master = nilai total
dalam batch").

Lapis verifikasi:
  A. Per batch (customer): `SUM(jumlah)` batch computed
     vs `staging_master.total_invoice` dari baris closing batch
     (baris terakhir yang total_invoice-nya terisi).
  B. Per agen: `SUM(batch_total) - SUM(pembayaran)` computed
     vs MAX(`staging_master.piutang_berjalan`) raw.

Penggunaan:
    python -m scripts.verify_computed_vs_raw "ACONG GROUP"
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

_EPS = 1.0  # toleransi 1 rupiah


def fetch_rows(agen: str):
    with pg_engine.connect() as conn:
        return conn.execute(text("""
            SELECT master_id, nama_customer, jumlah, pembayaran,
                   total_invoice, piutang_berjalan, jatuh_tempo,
                   batch_id, batch_seq
              FROM transaksi.staging_master
             WHERE nama_agen = :a
             ORDER BY nama_customer, master_id
        """), {"a": agen}).fetchall()


def check_batch_total(agen: str) -> int:
    """A. Cek per-batch: SUM(jumlah) vs staging_master.total_invoice raw."""
    rows = fetch_rows(agen)
    per_batch: dict[tuple[str, str], list] = defaultdict(list)
    for r in rows:
        if r.batch_id is None:
            continue
        per_batch[(str(r.nama_customer or ""), str(r.batch_id))].append(r)

    failed = 0
    print(f"\n=== A. Per-Batch: SUM(jumlah) vs total_invoice (RAW) — {agen} ===")
    print(f"{'Customer':<32} {'Batch':<20} {'SUM(jml)':>14} "
          f"{'total_invoice RAW':>20} {'Diff':>10} {'St':>4}")
    print("-" * 108)
    for (cust, bid), brows in sorted(per_batch.items()):
        sum_jumlah = sum(parse_number(b.jumlah) or 0.0 for b in brows)
        # Ambil raw total_invoice dari baris closing (yang nilainya non-NULL
        # dan non-zero). Baris closing = baris terakhir dengan nilai.
        raw_ti = 0.0
        for b in brows:
            v = parse_number(b.total_invoice)
            if v is not None and v > 0:
                raw_ti = v  # pakai nilai terakhir (closing row)
        diff = abs(sum_jumlah - raw_ti)
        ok = diff <= _EPS or (raw_ti == 0 and sum_jumlah == 0)
        if not ok:
            failed += 1
        status = "OK" if ok else "FAIL"
        print(f"{cust:<32} {bid:<20} {sum_jumlah:>14,.0f} "
              f"{raw_ti:>20,.0f} {diff:>10,.0f} {status:>4}")
    return failed


def check_piutang_berjalan(agen: str) -> int:
    """B. Cek per-agen: SUM(batch) - SUM(pembayaran) vs piutang_berjalan raw."""
    rows = fetch_rows(agen)
    if not rows:
        print(f"\n=== B. Per-Agen — {agen}: (tidak ada data) ===")
        return 0

    # Karena user bilang `total_invoice` raw = SUM(jumlah) per batch,
    # maka SUM(batch) = SUM(jumlah) semua baris = SUM(total_invoice raw) benar.
    # Kita hitung computed:
    sum_jumlah = sum(parse_number(r.jumlah) or 0.0 for r in rows)
    sum_bayar = sum(parse_number(r.pembayaran) or 0.0 for r in rows)
    computed_pb = sum_jumlah - sum_bayar

    raw_pb = 0.0
    for r in rows:
        v = parse_number(r.piutang_berjalan)
        if v is not None:
            raw_pb = v  # nilai terakhir (closing row agen)

    diff = abs(computed_pb - raw_pb)
    ok = diff <= _EPS or (raw_pb == 0 and computed_pb == 0)
    status = "OK" if ok else "FAIL"
    print(f"\n=== B. Per-Agen — {agen} ===")
    print(f"  SUM(jumlah)           : Rp{sum_jumlah:>18,.0f}")
    print(f"  SUM(pembayaran)       : Rp{sum_bayar:>18,.0f}")
    print(f"  Computed piutang      : Rp{computed_pb:>18,.0f}")
    print(f"  Raw piutang_berjalan  : Rp{raw_pb:>18,.0f}")
    print(f"  Diff                  : Rp{diff:>18,.0f}   [{status}]")
    return 0 if ok else 1


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    if not argv:
        print("Usage: python -m scripts.verify_computed_vs_raw <AGEN>")
        return 2
    agen = argv[0].strip()

    f1 = check_batch_total(agen)
    f2 = check_piutang_berjalan(agen)

    print(f"\nRINGKASAN {agen}: batch_fail={f1}, piutang_fail={f2}")
    return 0 if (f1 + f2) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())