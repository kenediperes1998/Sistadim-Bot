#!/usr/bin/env python3
"""Dump kolom PEMBAYARAN per baris (bukan FIFO) untuk verifikasi.

Cara pakai:
    python -m scripts.dump_pembayaran_batch \
        --agen "ACONG GROUP" --sub-agent "ACONG KIRIM" \
        --from 2026-10-08 --to 2026-10-14
"""
from __future__ import annotations
import argparse, sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))


def main() -> int:
    from sqlalchemy import text
    from src.database.connection import pg_engine

    p = argparse.ArgumentParser()
    p.add_argument("--agen", default="ACONG GROUP")
    p.add_argument("--sub-agent", required=True)
    p.add_argument("--from", dest="from_date", required=True)
    p.add_argument("--to", dest="to_date", required=True)
    args = p.parse_args()

    sql = text("""
        SELECT master_id, tanggal, nama_customer, jumlah, pembayaran,
            total_invoice, piutang_berjalan, catatan
        FROM transaksi.staging_master
        WHERE nama_agen = :agen
        AND nama_customer = :sub
        AND to_date(tanggal, 'DD-MM-YYYY') >= to_date(:fd, 'YYYY-MM-DD')
        AND to_date(tanggal, 'DD-MM-YYYY') <= to_date(:td, 'YYYY-MM-DD')
        ORDER BY master_id
    """)
    with pg_engine.connect() as conn:
        rows = conn.execute(sql, {
            "agen": args.agen, "sub": args.sub_agent,
            "fd": args.from_date, "td": args.to_date,
        }).fetchall()

    print(f"Filter: agen={args.agen} sub={args.sub_agent} "
          f"tgl={args.from_date}..{args.to_date}")
    print(f"Rows: {len(rows)}")
    print("-" * 110)
    total_byr = 0.0
    for r in rows:
        m = dict(r._mapping)
        try:
            byr = float(m["pembayaran"] or 0)
        except (TypeError, ValueError):
            byr = 0.0
        total_byr += byr
        print(
            f"mid={m['master_id']:<6} tgl={str(m['tanggal']):<12} "
            f"jumlah={m['jumlah']!s:<12} pembayaran={m['pembayaran']!s:<12} "
            f"TI={m['total_invoice']!s:<12} catatan={str(m['catatan'] or '')[:60]}"
        )
    print("-" * 110)
    print(f"TOTAL pembayaran (SUM kolom PEMBAYARAN) = Rp{int(total_byr):,}"
          .replace(",", "."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())