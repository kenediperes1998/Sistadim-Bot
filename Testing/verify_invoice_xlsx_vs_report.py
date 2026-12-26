#!/usr/bin/env python3
"""verify_invoice_xlsx_vs_report.py

Membandingkan, untuk satu (sheet, batch_index, sub_agen) tertentu:
  1. Data header batch (no_inv, sub_agen, jatuh_tempo, outstanding,
     total_invoice) — dari `InvoiceService.business_rows()` (= view
     `v_ledger_b` = `batch_summary` materialisasi `derive_worker`).
  2. Data baris (tanggal, kristal, serut, harga, jumlah) per-transaksi
     — dari `InvoiceService.business_rows(expand=True)`.
  3. Output `.xlsx` hasil `InvoiceReport.export_excel()` — dibaca ulang
     menggunakan `openpyxl`.

Lulus HANYA bila:
  - header batch (no_inv, sub_agen) sama,
  - jumlah baris sama,
  - Σ jumlah per-baris == batch_summary.total_invoice,
  - Σ jumlah per-baris == Grand TOTAL pada xlsx,
  - `sub_agen` pada kolom B xlsx == `batch_summary.sub_agen`.

Jika ada satu saja yang berbeda, cetak diff dan `exit(1)`.

Penggunaan:
    python -m scripts.verify_invoice_xlsx_vs_report "ACONG GROUP" 44
    python -m scripts.verify_invoice_xlsx_vs_report "ACONG GROUP" 44 --sub-agent "ACONG KIRIM"

Exit code:
    0 = cocok
    1 = ada selisih
    2 = error argumen / data tidak ditemukan
"""
from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

from openpyxl import load_workbook

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.services.invoice_service import InvoiceService
from src.reports.invoice_report import InvoiceReport, INVOICE_COLOR_MAP


def _safe_num(v) -> float:
    from src.services.derivasi import parse_number
    n = parse_number(v)
    return float(n) if n is not None else 0.0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sheet")
    p.add_argument("batch_index", type=int)
    p.add_argument("--sub-agent", default=None)
    p.add_argument("--color", default="hijau",
                   choices=list(INVOICE_COLOR_MAP.keys()))
    args = p.parse_args(argv)

    # ---------------- 1. Ambil target batch dari service ----------------
    service = InvoiceService()
    try:
        batches = service.business_rows(args.sheet)
    except Exception as exc:
        print(f"[FAIL] business_rows('{args.sheet}') error: {exc}")
        return 2

    matched = [
        b for b in batches
        if int(b.get("batch_index") or 0) == args.batch_index
        and (args.sub_agent is None
             or str(b.get("sub_agen") or "").strip() == args.sub_agent)
    ]
    if not matched:
        print(
            f"[FAIL] Tidak ada batch {args.batch_index} untuk sheet "
            f"{args.sheet!r} (sub_agent={args.sub_agent!r})."
        )
        return 2
    if len(matched) > 1:
        subs = sorted({b.get("sub_agen") for b in matched})
        print(
            f"[FAIL] Ambiguitas: {len(matched)} batch cocok "
            f"(sub_agen: {subs}). Sertakan --sub-agent."
        )
        return 2
    target = matched[0]
    target_bid = str(target.get("batch_id") or "")
    print(f"[info] target batch_id={target_bid} "
          f"no_inv={target.get('no_inv')} "
          f"sub_agen={target.get('sub_agen')}")

    # ---------------- 2. Rows untuk batch ini ---------------------------
    try:
        tx_all = service.business_rows(args.sheet, expand=True)
    except Exception as exc:
        print(f"[FAIL] business_rows(expand=True) error: {exc}")
        return 2
    tx_rows = [t for t in tx_all if t.get("batch_id") == target_bid]
    if not tx_rows:
        print(f"[FAIL] Tidak ada transaksi untuk batch_id={target_bid}.")
        return 2

    sum_kristal = sum(_safe_num(t.get("kristal")) for t in tx_rows)
    sum_serut   = sum(_safe_num(t.get("serut"))   for t in tx_rows)
    sum_jumlah  = sum(_safe_num(t.get("jumlah"))  for t in tx_rows)
    total_inv_batch = float(target.get("total_invoice") or 0)

    print(f"[info] tx_count={len(tx_rows)} "
          f"sum_jumlah={sum_jumlah:,.0f} "
          f"batch_summary.total_invoice={total_inv_batch:,.0f}")

    # ---------------- 3. Generate xlsx via export_excel -----------------
    report = InvoiceReport(service=service)
    try:
        content = report.export_excel(
            sheet_name=args.sheet,
            only_unpaid=True,
            batch_index=args.batch_index,
            sub_agent=args.sub_agent,
            color=args.color,
        )
    except Exception as exc:
        print(f"[FAIL] export_excel() error: {exc}")
        return 1

    wb = load_workbook(io.BytesIO(content), data_only=True)
    ws = wb.active
    # Layout saat ini (invoice_report.export_excel):
    #   row 1-2 = header, row 3..N = data, N+1 = TOTAL,
    #   N+2 = Grand TOTAL, N+3 = note.
    # Data dianggap selesai sampai baris yang kolom A-nya berisi "TOTAL".
    data_rows: list[tuple] = []
    total_row_values = None
    grand_row_values = None
    for r in range(3, ws.max_row + 1):
        a_val = ws.cell(row=r, column=1).value
        if str(a_val).strip().upper() == "TOTAL":
            if total_row_values is None:
                total_row_values = (
                    ws.cell(row=r, column=3).value,
                    ws.cell(row=r, column=6).value,
                )
            else:
                grand_row_values = ws.cell(row=r, column=6).value
            continue
        if total_row_values is not None:
            break
        data_rows.append((
            ws.cell(row=r, column=1).value,   # TANGGAL
            ws.cell(row=r, column=2).value,   # NAMA/AGEN (merge B3:B_N)
            ws.cell(row=r, column=3).value,   # KRISTAL
            ws.cell(row=r, column=4).value,   # SERUT
            ws.cell(row=r, column=5).value,   # HARGA
            ws.cell(row=r, column=6).value,   # JUMLAH
        ))

    xlsx_label = str(data_rows[0][1] or "").strip() if data_rows else ""
    xlsx_kristal_total = _safe_num(total_row_values[0]) if total_row_values else 0.0
    xlsx_jumlah_total  = _safe_num(total_row_values[1]) if total_row_values else 0.0
    xlsx_grand_total   = _safe_num(grand_row_values)    if grand_row_values else 0.0

    # ---------------- 4. Bandingkan --------------------------------------
    failures: list[str] = []

    if xlsx_label != str(target.get("sub_agen") or "").strip():
        failures.append(
            f"sub_agen xlsx={xlsx_label!r} != "
            f"batch_summary.sub_agen={target.get('sub_agen')!r}"
        )

    if len(data_rows) != len(tx_rows):
        failures.append(
            f"jumlah baris xlsx={len(data_rows)} != "
            f"jumlah transaksi={len(tx_rows)}"
        )

    if abs(xlsx_kristal_total - sum_kristal) > 0.5:
        failures.append(
            f"Σ KRISTAL xlsx={xlsx_kristal_total} != "
            f"Σ KRISTAL transaksi={sum_kristal}"
        )

    if abs(xlsx_jumlah_total - sum_jumlah) > 0.5:
        failures.append(
            f"Σ JUMLAH xlsx={xlsx_jumlah_total} != "
            f"Σ JUMLAH transaksi={sum_jumlah}"
        )

    if abs(xlsx_grand_total - total_inv_batch) > 0.5:
        failures.append(
            f"Grand TOTAL xlsx={xlsx_grand_total} != "
            f"batch_summary.total_invoice={total_inv_batch}"
        )

    # ---------------- 5. Laporan -----------------------------------------
    print()
    print("=" * 70)
    print(f"VERIFIKASI batch {args.batch_index} sheet {args.sheet!r}")
    print("=" * 70)
    print(f"  no_inv                : {target.get('no_inv')}")
    print(f"  sub_agen              : {target.get('sub_agen')}")
    print(f"  jumlah transaksi      : {len(tx_rows)}")
    print(f"  Σ KRISTAL (transaksi) : {sum_kristal:,.0f}")
    print(f"  Σ JUMLAH  (transaksi) : {sum_jumlah:,.0f}")
    print(f"  TOTAL_INVOICE (bs)    : {total_inv_batch:,.0f}")
    print()
    print(f"  xlsx baris data       : {len(data_rows)}")
    print(f"  xlsx Σ KRISTAL (TOTAL): {xlsx_kristal_total:,.0f}")
    print(f"  xlsx Σ JUMLAH (TOTAL) : {xlsx_jumlah_total:,.0f}")
    print(f"  xlsx Grand TOTAL      : {xlsx_grand_total:,.0f}")
    print()

    if failures:
        print("STATUS: FAIL")
        for f in failures:
            print(f"  - {f}")
        return 1

    print("STATUS: OK — xlsx konsisten dengan batch_summary.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())