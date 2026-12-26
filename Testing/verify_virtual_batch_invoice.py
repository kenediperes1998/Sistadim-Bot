#!/usr/bin/env python3
"""verify_virtual_batch_invoice.py — Verifikasi Virtual Batch Invoice.

Cek:
  [A] STATIC — method virtual_batch_rows() & virtual_batch_detail()
      TIDAK mereferensi nama tabel terlarang (C.1): transaksi.batch,
      transaksi.batch_summary, v_ledger_b. Hanya staging_master dan
      agen yang boleh dibaca.

  [B] RUNTIME — untuk rentang tanggal yang mencakup 1 batch penuh
      (diambil dari tanggal_awal/tanggal_akhir batch standar), nilai
      virtual_batch_rows() IDENTIK dengan business_rows():
         batch_index, no_inv, total_invoice, pembayaran,
         outstanding, is_unpaid.

  [C] EXPORT — export_excel(date_from=..., date_to=...) menghasilkan
      xlsx (>500 byte) dengan struktur yang dapat dibuka openpyxl.

  [D] FIFO — untuk setiap batch: |outstanding| virtual == standar.

Penggunaan:
    python -m scripts.verify_virtual_batch_invoice
    python -m scripts.verify_virtual_batch_invoice --sheet "ACONG GROUP"
    python -m scripts.verify_virtual_batch_invoice --sub-agent "ACONG KIRIM"

Exit 0 = semua lulus.
"""
from __future__ import annotations

import argparse
import inspect
import io
import re
import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.services.invoice_service import InvoiceService
from src.services.derivasi import parse_date_loose
from src.reports.invoice_report import InvoiceReport

_FORBIDDEN_PATTERNS = (
    re.compile(r"transaksi\.batch_summary"),
    re.compile(r"v_ledger_b"),
    re.compile(r"transaksi\.batch(?!_)"),
)


def _check_forbidden_source() -> int:
    print("[A] STATIC — method virtual TIDAK mereferensi tabel terlarang")
    fail = 0
    for name in ("virtual_batch_rows", "virtual_batch_detail"):
        method = getattr(InvoiceService, name)
        src = inspect.getsource(method)
        for pat in _FORBIDDEN_PATTERNS:
            for m in pat.finditer(src):
                print(f"  FAIL {name}: referensi terlarang {m.group(0)!r}")
                fail += 1
    if fail == 0:
        print("  OK — semua referensi ke staging_master/agen saja")
    return fail


def _pick_test_batch(business_rows, sheet, sub_agent):
    for r in business_rows:
        if not r.get("tanggal_awal") or not r.get("tanggal_akhir"):
            continue
        if not r.get("sub_agen"):
            continue
        if sub_agent and str(r["sub_agen"]).strip() != sub_agent:
            continue
        return r
    return None


def _check_runtime(sheet: str | None, sub_agent: str | None) -> int:
    print("\n[B] RUNTIME — virtual vs standard untuk 1 batch penuh")
    svc = InvoiceService()
    sheets = svc.list_sheets()
    if not sheets:
        print("  SKIP — tidak ada sheet di ledger")
        return 0
    target_sheet = sheet or sheets[0]

    try:
        business = svc.business_rows(target_sheet)
    except Exception as exc:
        print(f"  FAIL business_rows: {exc}")
        return 1
    if not business:
        print("  SKIP — tidak ada batch untuk sheet ini")
        return 0

    target = _pick_test_batch(business, target_sheet, sub_agent)
    if target is None:
        print("  SKIP — tidak ada batch dengan tanggal_awal/akhir + sub_agen")
        return 0

    d_from = parse_date_loose(target["tanggal_awal"])
    d_to = parse_date_loose(target["tanggal_akhir"])
    if d_from is None or d_to is None:
        print("  SKIP — tanggal batch tidak dapat diparse")
        return 0

    try:
        virtual = svc.virtual_batch_rows(
            target_sheet, date_from=d_from, date_to=d_to,
            sub_agent=str(target["sub_agen"]).strip(),
        )
    except Exception as exc:
        print(f"  FAIL virtual_batch_rows: {exc}")
        return 1

    same = next(
        (v for v in virtual if v["batch_id"] == target["batch_id"]), None,
    )
    if same is None:
        print(f"  FAIL batch {target['batch_id']!r} tidak muncul di virtual")
        return 1

    print(f"  batch_id={target['batch_id']!r} "
          f"sheet={target_sheet!r} sub_agen={target['sub_agen']!r}")
    print(f"  range=({d_from.isoformat()}, {d_to.isoformat()})")

    fail = 0
    for field in ("batch_index", "no_inv", "total_invoice",
                  "pembayaran", "outstanding", "is_unpaid"):
        v = same.get(field)
        s = target.get(field)
        if v != s:
            print(f"  FAIL {field}: virtual={v!r} standard={s!r}")
            fail += 1
        else:
            print(f"  OK   {field}: {v!r}")
    return fail


def _check_export(sheet: str | None, sub_agent: str | None) -> int:
    print("\n[C] EXPORT — export_excel(date_from, date_to)")
    svc = InvoiceService()
    sheets = svc.list_sheets()
    if not sheets:
        print("  SKIP — tidak ada sheet di ledger")
        return 0
    target_sheet = sheet or sheets[0]

    try:
        business = svc.business_rows(target_sheet)
    except Exception as exc:
        print(f"  FAIL business_rows: {exc}")
        return 1
    target = _pick_test_batch(business, target_sheet, sub_agent)
    if target is None:
        print("  SKIP — tidak ada batch dengan tanggal_awal/akhir + sub_agen")
        return 0
    d_from = parse_date_loose(target["tanggal_awal"])
    d_to = parse_date_loose(target["tanggal_akhir"])
    if d_from is None or d_to is None:
        print("  SKIP — tanggal batch tidak dapat diparse")
        return 0

    try:
        content = InvoiceReport(service=svc).export_excel(
            sheet_name=target_sheet,
            batch_index=target["batch_index"],
            sub_agent=str(target["sub_agen"]).strip(),
            only_unpaid=False,
            date_from=d_from,
            date_to=d_to,
        )
    except Exception as exc:
        print(f"  FAIL export_excel: {exc}")
        return 1

    if not content or len(content) < 500:
        print(f"  FAIL xlsx terlalu kecil: {len(content or b'')} bytes")
        return 1
    print(f"  OK — xlsx = {len(content)} bytes")

    # buka dengan openpyxl untuk sanity check struktur
    try:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(content), data_only=True)
        ws = wb.active
        if ws.max_row < 3:
            print(f"  FAIL struktur xlsx terlalu pendek: rows={ws.max_row}")
            return 1
        print(f"  OK — struktur xlsx: sheet={ws.title!r} rows={ws.max_row}")
    except Exception as exc:
        print(f"  FAIL openpyxl load: {exc}")
        return 1
    return 0


def _check_fifo(sheet: str | None, sub_agent: str | None) -> int:
    print("\n[D] FIFO — outstanding virtual == standar")
    svc = InvoiceService()
    sheets = svc.list_sheets()
    if not sheets:
        print("  SKIP — tidak ada sheet di ledger")
        return 0
    target_sheet = sheet or sheets[0]
    try:
        business = svc.business_rows(target_sheet)
    except Exception as exc:
        print(f"  FAIL business_rows: {exc}")
        return 1
    target = _pick_test_batch(business, target_sheet, sub_agent)
    if target is None:
        print("  SKIP — tidak ada batch dengan tanggal_awal/akhir + sub_agen")
        return 0
    d_from = parse_date_loose(target["tanggal_awal"])
    d_to = parse_date_loose(target["tanggal_akhir"])
    if d_from is None or d_to is None:
        print("  SKIP — tanggal batch tidak dapat diparse")
        return 0
    try:
        virtual = svc.virtual_batch_rows(
            target_sheet, date_from=d_from, date_to=d_to,
            sub_agent=str(target["sub_agen"]).strip(),
        )
    except Exception as exc:
        print(f"  FAIL virtual_batch_rows: {exc}")
        return 1
    fail = 0
    for v in virtual:
        s = next(
            (b for b in business if b["batch_id"] == v["batch_id"]),
            None,
        )
        if s is None:
            continue
        dv = float(v.get("outstanding") or 0)
        ds = float(s.get("outstanding") or 0)
        if abs(dv - ds) > 0.01:
            print(f"  FAIL {v['batch_id']}: outstanding "
                  f"virtual={dv} standard={ds}")
            fail += 1
        else:
            print(f"  OK   {v['batch_id']}: outstanding={dv}")
    return fail


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sheet", default=None)
    p.add_argument("--sub-agent", default=None)
    args = p.parse_args(argv)

    total = 0
    total += _check_forbidden_source()
    total += _check_runtime(args.sheet, args.sub_agent)
    total += _check_export(args.sheet, args.sub_agent)
    total += _check_fifo(args.sheet, args.sub_agent)

    print("\n" + "=" * 60)
    if total == 0:
        print("EXIT 0 — SEMUA VERIFIKASI LULUS")
        return 0
    print(f"EXIT 1 — {total} kegagalan")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())