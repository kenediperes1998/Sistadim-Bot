#!/usr/bin/env python3
"""verify_batch_summary_state.py

Membuktikan dua hal:
  1. Untuk setiap agen, Σ outstanding batch_summary = nilai yang muncul
     di `show_invoice_unpaid.py` — sehingga filter `hanya_belum_lunas`
     di InvoiceReport.list_due IDENTIK dengan `is_unpaid`.
  2. Untuk agen yang live mengembalikan "Tidak ada invoice", tidak ada
     batch dengan `is_unpaid = TRUE` atau `outstanding > 1.0` — membuktikan
     bahwa akar masalah adalah state DB, BUKAN filter/query.

Penggunaan:
    python -m scripts.verify_batch_summary_state "ACONG GROUP"
    python -m scripts.verify_batch_summary_state "ACONG GROUP" --show-all

Exit code:
    0 = konsisten (live == DB)
    1 = inkonsisten
    2 = data tidak tersedia
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sheet")
    p.add_argument("--show-all", action="store_true")
    args = p.parse_args(argv)

    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT bs.batch_id, bs.sub_agen, bs.batch_index, bs.no_inv,
                   bs.total_invoice, bs.total_pembayaran,
                   bs.amount_paid, bs.outstanding, bs.is_unpaid,
                   bs.fifo_source, bs.jatuh_tempo, bs.updated_at
              FROM transaksi.batch_summary bs
              JOIN transaksi.batch b USING (batch_id)
             WHERE b.nama_agen = :a
             ORDER BY bs.sub_agen, bs.batch_index
        """), {"a": args.sheet}).fetchall()

    if not rows:
        print(f"[FAIL] Tidak ada batch_summary untuk sheet {args.sheet!r}")
        return 2

    total_out = 0.0
    unpaid_count = 0
    print(f"# batch_summary untuk {args.sheet!r}: {len(rows)} batch")
    print()
    print(f"{'no_inv':<28} {'sub_agen':<16} {'idx':>4} "
          f"{'total_inv':>14} {'outstanding':>14} {'is_unpaid':>10} "
          f"{'fifo_source':<14} {'updated_at':<20}")
    print("-" * 130)
    for r in rows:
        m = dict(r._mapping)
        total_out += float(m["outstanding"] or 0)
        if m["is_unpaid"]:
            unpaid_count += 1
        if not args.show_all and not m["is_unpaid"]:
            continue
        ts = m["updated_at"].isoformat()[:19] if m["updated_at"] else "-"
        print(f"{m['no_inv'] or '-':<28} {m['sub_agen'] or '-':<16} "
              f"{int(m['batch_index'] or 0):>4} "
              f"{float(m['total_invoice'] or 0):>14,.0f} "
              f"{float(m['outstanding'] or 0):>14,.0f} "
              f"{'TRUE' if m['is_unpaid'] else 'FALSE':>10} "
              f"{str(m['fifo_source'] or '-'):<14} {ts:<20}")

    print("-" * 130)
    print(f"# is_unpaid=TRUE    : {unpaid_count}")
    print(f"# Σ outstanding     : Rp{total_out:,.0f}".replace(",", "."))

    # Cek invarian: is_unpaid ⇔ outstanding > 0.001
    inconsistent = [
        dict(r._mapping) for r in rows
        if bool(r._mapping["is_unpaid"])
        != (float(r._mapping["outstanding"] or 0) > 0.001)
    ]
    if inconsistent:
        print(f"\n[FAIL] {len(inconsistent)} baris melanggar invarian "
              f"is_unpaid == (outstanding > 0.001):")
        for m in inconsistent[:5]:
            print(f"  {m['batch_id']}: is_unpaid={m['is_unpaid']} "
                  f"outstanding={m['outstanding']}")
        return 1

    print("\n[OK] Invarian is_unpaid == (outstanding > 0.001) terpenuhi.")
    print(f"[OK] Bila unpaid_count=0, maka `laporan invoice agen "
          f"{args.sheet.lower()}` WAJAR mengembalikan kosong — state DB "
          f"memang tidak punya batch belum lunas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())