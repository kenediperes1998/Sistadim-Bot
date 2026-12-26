#!/usr/bin/env python3
"""Bandingkan `Σ(JUMLAH)` per batch dari:
   1. `export_excel` (yang dipakai user download)
   2. `InvoiceReport` chat (yang user baca di WhatsApp)

Keduanya HARUS identik karena sama-sama memakai
`InvoiceService.business_rows` (dengan `__batch_id` dari `derivasi`).

Jika berbeda → ada bug di salah satu jalur.

Pemakaian:
    python -m Testing.compare_excel_vs_report --sheet GRAHA
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE.parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.reports.invoice_report import InvoiceReport
from src.services.invoice_service import InvoiceService


def _format_rp(v: float) -> str:
    sign = "-" if v < 0 else ""
    return f"{sign}Rp{abs(v):,.0f}".replace(",", ".")


def _excel_batch_totals(sheet: str) -> list[dict]:
    """Ambil total per batch lewat jalur yang sama dengan `export_excel`."""
    service = InvoiceService()
    # `export_excel` memakai `_collect(...detail=True)` yang memanggil
    # `business_rows(expand=True)`; total per invoice = `total_invoice`
    # dari baris pertama tiap batch.
    rows = service.business_rows(sheet, expand=True)
    by_inv: dict[str, dict] = {}
    for r in rows:
        no_inv = str(r.get("no_inv") or "")
        if not no_inv:
            continue
        if no_inv not in by_inv:
            by_inv[no_inv] = {
                "no_inv": no_inv,
                "batch_index": r.get("batch_index"),
                "kristal": 0.0,
                "serut": 0.0,
                "harga": r.get("harga") or 0,
                "total": 0.0,
            }
        by_inv[no_inv]["kristal"] += float(r.get("kristal") or 0)
        by_inv[no_inv]["serut"] += float(r.get("serut") or 0)
        by_inv[no_inv]["total"] += float(r.get("jumlah") or 0)
    return list(by_inv.values())


def _report_batch_totals(sheet: str) -> dict[str, dict]:
    """Ambil total per batch lewat jalur yang sama dengan chat."""
    report = InvoiceReport()
    batches = report.service.business_rows(sheet, expand=False)
    return {str(b.get("no_inv")): b for b in batches if b.get("no_inv")}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--sheet", required=True)
    args = p.parse_args(argv)

    print(f"Sheet: {args.sheet}")
    excel = _excel_batch_totals(args.sheet)
    report = _report_batch_totals(args.sheet)

    print(f"Batch di Excel     : {len(excel)}")
    print(f"Batch di Laporan   : {len(report)}")

    if len(excel) != len(report):
        print("[WARN] Jumlah batch BEDA antara dua jalur (seharusnya sama).")

    mismatches = 0
    header = (
        f"{'NO_INVOICE':<30} "
        f"{'EXCEL':>18} {'LAPORAN':>18} {'DIFF':>18}"
    )
    print(header)
    print("-" * len(header))

    for e in excel:
        no_inv = e["no_inv"]
        r = report.get(no_inv)
        if r is None:
            print(f"{no_inv:<30} {_format_rp(e['total']):>18} "
                  f"{'(missing)':>18} {'?':>18}  ⚠")
            mismatches += 1
            continue
        diff = float(e["total"]) - float(r.get("total_invoice") or 0)
        marker = "" if abs(diff) < 0.01 else "  ⚠"
        if abs(diff) >= 0.01:
            mismatches += 1
        print(f"{no_inv:<30} "
              f"{_format_rp(float(e['total'])):>18} "
              f"{_format_rp(float(r.get('total_invoice') or 0)):>18} "
              f"{_format_rp(diff):>18}{marker}")

    print("-" * len(header))
    if mismatches == 0:
        print("[OK] Excel == Laporan invoice (identik).")
        return 0
    print(f"[MISMATCH] {mismatches} batch berbeda → ada bug di salah satu jalur.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())