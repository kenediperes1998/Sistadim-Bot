#!/usr/bin/env python3
"""Verifikasi scope export == scope chat find_invoice.

Cara pakai:
    python -m scripts.verify_export_scope
"""
from __future__ import annotations
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))


def main() -> int:
    from src.reports.invoice_report import InvoiceReport

    report = InvoiceReport()
    failures = 0

    # 1. CHAT scope — find_invoice memfilter via no_inv
    chat = report.find_invoice("INV/ACONG KIRIM/062")
    chat_msg = chat.get("message") or ""
    print("[CHAT] find_invoice('INV/ACONG KIRIM/062'):")
    print(chat_msg[:200])
    print()

    # 2. EXPORT scope — TANPA sub_agent (legacy, SALAH)
    rows_legacy = report._collect(
        sheet_name="ACONG GROUP",
        batch_index=62,
        detail=True,
    )
    total_legacy = sum(float(r.get("total_invoice") or 0) for r in rows_legacy)
    print(f"[EXPORT legacy] batch=62 tanpa sub_agent → {len(rows_legacy)} baris "
          f"= Rp{int(total_legacy):,}".replace(",", "."))

    # 3. EXPORT scope — DENGAN sub_agent (setelah fix)
    rows_fixed = report._collect(
        sheet_name="ACONG GROUP",
        sub_agent="ACONG KIRIM",
        batch_index=62,
        detail=True,
    )
    total_fixed = sum(float(r.get("total_invoice") or 0) for r in rows_fixed)
    print(f"[EXPORT fixed ] batch=62 sub_agent='ACONG KIRIM' → "
          f"{len(rows_fixed)} baris = Rp{int(total_fixed):,}".replace(",", "."))
    print()

    # 4. Bandingkan dengan chat (via business_rows langsung)
    from src.services.invoice_service import InvoiceService
    svc = InvoiceService()
    chat_rows = [
        r for r in svc.business_rows("ACONG GROUP")
        if str(r.get("no_inv") or "") == "INV/ACONG KIRIM/062"
    ]
    chat_total = sum(float(r["total_invoice"]) for r in chat_rows)
    print(f"[CHAT business_rows] INV/ACONG KIRIM/062 = "
          f"Rp{int(chat_total):,}".replace(",", "."))
    print()

    # 5. Cek konsistensi
    if abs(chat_total - total_fixed) > 1:
        print(f"FAIL: chat={chat_total} vs export_fixed={total_fixed}")
        failures += 1
    else:
        print("OK: chat == export_fixed (sub_agent diteruskan)")

    if total_legacy > total_fixed + 1:
        print(f"INFO: export_legacy lebih besar "
              f"(+Rp{int(total_legacy - total_fixed):,}) — "
              f"ini bug yang diperbaiki".replace(",", "."))

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())