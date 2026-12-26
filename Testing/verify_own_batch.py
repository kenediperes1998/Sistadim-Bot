#!/usr/bin/env python3
"""Verifikasi patch own-batch status + display total_pembayaran.

Cara pakai:
    python -m Testing.verify_own_batch
"""
from __future__ import annotations
import sys
from pathlib import Path
from datetime import date

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))


def _fmt(v) -> str:
    try:
        return f"Rp{int(float(v)):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(v)


def main() -> int:
    from src.services.invoice_service import InvoiceService

    svc = InvoiceService()
    failures = 0

    targets = [
        ("ACONG KIRIM", 62),
        ("ACONG AMBIL", 62),
    ]

    rows = svc.business_rows("ACONG GROUP", today=date.today())
    print(f"business_rows('ACONG GROUP') count = {len(rows)}")
    print("-" * 110)

    for sub_name, idx in targets:
        match = [
            r for r in rows
            if str(r.get("sub_agen") or "").strip() == sub_name
               and int(r.get("batch_index") or 0) == idx
        ]
        if not match:
            print(f"[MISS] {sub_name} batch #{idx} tidak ditemukan")
            failures += 1
            continue

        r = match[0]
        print(f"[{r['no_inv']}]")
        print(f"  total_invoice        = {_fmt(r['total_invoice'])}")
        print(f"  pembayaran           = {_fmt(r['pembayaran'])}")
        print(f"  outstanding (own)    = {_fmt(r['outstanding'])}")
        print(f"  fifo_outstanding     = {_fmt(r.get('fifo_outstanding'))}")
        print(f"  amount_paid (FIFO)   = {_fmt(r.get('amount_paid'))}")
        print(f"  status               = {r['status']}")
        print(f"  is_unpaid            = {r['is_unpaid']}")
        print(f"  catatan              = {r['catatan']}")
        print()

        # Cek konsistensi internal: status ↔ own outstanding
        own_unpaid = (r['total_invoice'] - r['pembayaran']) > 0.001
        if r['is_unpaid'] != own_unpaid:
            print(f"  [FAIL] is_unpaid={r['is_unpaid']} tidak konsisten "
                  f"dengan own diff {r['total_invoice'] - r['pembayaran']}")
            failures += 1

        if abs(r['outstanding'] - max(r['total_invoice'] - r['pembayaran'], 0)) > 0.001:
            print(f"  [FAIL] outstanding ≠ own diff")
            failures += 1

        # Cek display: catatan berisi total_pembayaran (bukan amount_paid)
        catatan = r['catatan']
        if own_unpaid and r['pembayaran'] > 0.001:
            expected_in_msg = _fmt(r['pembayaran'])
            if expected_in_msg not in catatan:
                print(f"  [FAIL] catatan tidak memuat pembayaran {expected_in_msg}: "
                      f"{catatan!r}")
                failures += 1

        # Status LUNAS ↔ is_unpaid False
        if not r['is_unpaid'] and r['status'] != 'LUNAS':
            print(f"  [FAIL] status={r['status']!r} untuk own_paid batch; "
                f"expected 'LUNAS' (Excel G formula)")
            failures += 1
        if r['status'] == 'LUNAS' and r['is_unpaid']:
            print(f"  [FAIL] status=LUNAS tapi is_unpaid=True")
            failures += 1
        if r['status'].startswith('PERINGATAN') and not r['is_unpaid']:
            print(f"  [FAIL] status={r['status']} tapi is_unpaid=False")
            failures += 1

    print("=" * 110)
    if failures:
        print(f"RINGKASAN: {failures} kegagalan")
        return 1
    print("RINGKASAN: semua cek LULUS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())