#!/usr/bin/env python3
"""Verifikasi invariant settlement: outstanding vs payment per batch.

Mengizinkan outstanding NEGATIF untuk batch overpaid (raw_payment > invoice).

Setelah re-derive dengan _settle_batches_fifo versi baru:
  Invariant 1: raw_pay >= inv − ε  ⇒  outstanding ∈ (-∞, 0]
               (0 = lunas, negatif = overpaid)
  Invariant 2: SUM(outstanding) == SUM(inv) − SUM(pay)  (toleransi Rp1)
"""
from __future__ import annotations
import sys
from pathlib import Path
_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def main() -> int:
    with pg_engine.connect() as c:
        rows = c.execute(text("""
            SELECT sub_agen, batch_index, total_invoice,
                   total_pembayaran, outstanding
              FROM transaksi.batch_summary
             WHERE total_invoice > 0
          """)).fetchall()

    fail = 0
    # Invariant 1: batch yang ter-overpaid TIDAK boleh outstanding > 0
    for r in rows:
        inv = float(r.total_invoice or 0)
        pay = float(r.total_pembayaran or 0)
        out = float(r.outstanding or 0)
        if pay >= inv - 0.001 and out > 0.001:
            print(f"[FAIL-INV1] {r.sub_agen}/{r.batch_index}: "
                  f"inv={inv} pay={pay} ⇒ bukan SHORTFALL, "
                  f"tapi outstanding={out}")
            fail += 1

    # Invariant 2: SUM(outstanding) == SUM(inv) − SUM(pay)
    total_inv = sum(float(r.total_invoice or 0) for r in rows)
    total_pay = sum(float(r.total_pembayaran or 0) for r in rows)
    total_out = sum(float(r.outstanding or 0) for r in rows)
    diff = (total_inv - total_pay) - total_out
    if abs(diff) > 1.0:
        print(f"[FAIL-INV2] total_inv={total_inv:.2f} "
              f"total_pay={total_pay:.2f} total_out={total_out:.2f} "
              f"selisih={diff:.2f}")
        fail += 1

    if fail == 0:
        print(f"[OK] Invariant FIFO terpenuhi untuk {len(rows)} batch "
              f"(termasuk outstanding negatif overpayment).")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())