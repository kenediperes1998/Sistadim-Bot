#!/usr/bin/env python3
"""verify_invoice_report_fix.py — verifikasi perbaikan Invoice Report.

Cakupan (data-driven, bukan asumsi):
  [1] _render_row chat: label baru (Tanggal Terbit Invoice, Pembayaran,
      Total Invoice); label lama (Kristal, Serut, Harga) hilang.
  [2] _collect_export: memetakan `tanggal_terbit_invoice` per baris
      (batch-level dari items[].jatuh_tempo).
  [3] InvoiceService.export_batch_detail & export_sheet_detail:
      SELECT items menyertakan `jatuh_tempo`.
  [4] export_excel: header memakai 5 kolom baru; layout sel sesuai.
  [5] Runtime export untuk satu batch nyata → xlsx 5 kolom dengan
      header & body sesuai request.

Jalankan:
    python -m scripts.verify_invoice_report_fix
    python -m scripts.verify_invoice_report_fix "ACONG GROUP" "ACONG KIRIM" 44
"""
from __future__ import annotations

import inspect
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_FAIL = 0


def _check(label: str, ok: bool, detail: str = "") -> None:
    global _FAIL
    mark = "OK  " if ok else "FAIL"
    msg = f"  [{mark}] {label}"
    if detail and not ok:
        msg += f" — {detail}"
    print(msg)
    if not ok:
        _FAIL += 1


# ---------------------------------------------------------------- [1]
def test_render_row() -> None:
    print("[1] _render_row (chat UI)")
    from src.reports.invoice_report import InvoiceReport
    src = inspect.getsource(InvoiceReport._render_row)
    _check("memuat label 'Tanggal Terbit Invoice'",
           "Tanggal Terbit Invoice" in src)
    _check("memuat label 'Pembayaran'", '"Pembayaran"' in src)
    _check("memuat label 'Total Invoice'", '"Total Invoice"' in src)
    _check("tidak memuat label 'Kristal'", '"Kristal"' not in src)
    _check("tidak memuat label 'Serut'", '"Serut"' not in src)
    _check("tidak memuat label 'Harga'", '"Harga"' not in src)


# ---------------------------------------------------------------- [2]
def test_collect_export() -> None:
    print("\n[2] _collect_export — mapping tanggal_terbit_invoice")
    from src.reports.invoice_report import InvoiceReport
    src = inspect.getsource(InvoiceReport._collect_export)
    _check("memuat kunci 'tanggal_terbit_invoice'",
           "tanggal_terbit_invoice" in src)
    _check("mengagregasi dari items[].jatuh_tempo",
           "jatuh_tempo" in src)
    _check("agregasi per batch_id (tanggal_terbit_by_bid)",
           "tanggal_terbit_by_bid" in src)


# ---------------------------------------------------------------- [3]
def test_service_selects() -> None:
    print("\n[3] InvoiceService SELECT items — kolom jatuh_tempo")
    from src.services.invoice_service import InvoiceService

    for name in ("export_batch_detail", "export_sheet_detail"):
        src = inspect.getsource(getattr(InvoiceService, name))
        has_items_jt = False
        if "items_sql" in src:
            items_block = src.split("items_sql")[1]
            has_items_jt = "jatuh_tempo" in items_block
        _check(f"{name}.items_sql memuat 'jatuh_tempo'", has_items_jt)


# ---------------------------------------------------------------- [4]
def test_export_excel_static() -> None:
    print("\n[4] export_excel — header & kolom")
    from src.reports.invoice_report import InvoiceReport
    src = inspect.getsource(InvoiceReport.export_excel)
    _check("header memuat 'TANGGAL TERBIT INVOICE'",
           '"TANGGAL TERBIT INVOICE"' in src)
    _check("header memuat 'PEMBAYARAN'", '"PEMBAYARAN"' in src)
    _check("header memuat 'TOTAL INVOICE'", '"TOTAL INVOICE"' in src)
    # Cek di area header (sebelum "# 4. Body")
    head_area = src.split("# 4. Body")[0]
    for old in ('"KRISTAL"', '"SERUT"', '"HARGA"', '"JUMLAH"'):
        _check(f"header tidak memuat {old}", old not in head_area)
    _check("lebar kolom C = TANGGAL TERBIT INVOICE",
           'ws.column_dimensions["C"].width = 18' in src)
    _check("lebar kolom D = PEMBAYARAN",
           'ws.column_dimensions["D"].width = 16' in src)


# ---------------------------------------------------------------- [5]
def test_runtime_export(sheet: str, sub_agent: str, batch_index: int) -> None:
    print(f"\n[5] Runtime export — {sheet!r}/{sub_agent!r}/{batch_index}")
    from src.reports.invoice_report import InvoiceReport

    try:
        content = InvoiceReport().export_excel(
            sheet_name=sheet, batch_index=batch_index,
            sub_agent=sub_agent, only_unpaid=False,
        )
    except Exception as exc:
        _check("export_excel berjalan", False,
               f"{type(exc).__name__}: {exc}")
        return

    _check("xlsx bytes dihasilkan",
           bool(content) and len(content) > 1000,
           f"len={len(content) if content else 0}")

    try:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(content), data_only=True)
        ws = wb.active
    except Exception as exc:
        _check("openpyxl dapat load bytes", False, str(exc))
        return

    # Header row 1 dan row 2 (untuk kolom merged B)
    row1 = [str(ws.cell(row=1, column=c).value or "").strip()
            for c in range(1, 6)]
    row2 = [str(ws.cell(row=2, column=c).value or "").strip()
            for c in range(1, 6)]
    print(f"        header row1: {row1}")
    print(f"        header row2: {row2}")

    _check("kolom A header = TANGGAL", row1[0] == "TANGGAL")
    _check("kolom B row1 = NAMA", row1[1] == "NAMA")
    _check("kolom B row2 = AGEN", row2[1] == "AGEN")
    _check("kolom C header = TANGGAL TERBIT INVOICE",
           row1[2] == "TANGGAL TERBIT INVOICE")
    _check("kolom D header = PEMBAYARAN",
           row1[3] == "PEMBAYARAN")
    _check("kolom E header = TOTAL INVOICE",
           row1[4] == "TOTAL INVOICE")

    # Baris 3 = body pertama (jika ada)
    if ws.max_row >= 3:
        row3 = [ws.cell(row=3, column=c).value for c in range(1, 6)]
        print(f"        body row3: {row3}")
        _check("body A3 berisi tanggal (bukan None)",
               row3[0] not in (None, ""))
        _check("body D3 berisi pembayaran (numeric)",
               isinstance(row3[3], (int, float)))
        _check("body E3 berisi total (numeric)",
               isinstance(row3[4], (int, float)))


def main(argv: list[str]) -> int:
    sheet = argv[0] if len(argv) >= 1 else "ACONG GROUP"
    sub_agent = argv[1] if len(argv) >= 2 else "ACONG KIRIM"
    batch_index = int(argv[2]) if len(argv) >= 3 else 44

    print("=" * 66)
    print("VERIFIKASI FIX — INVOICE REPORT")
    print("=" * 66)

    test_render_row()
    test_collect_export()
    test_service_selects()
    test_export_excel_static()
    test_runtime_export(sheet, sub_agent, batch_index)

    print("\n" + "=" * 66)
    if _FAIL:
        print(f"TOTAL FAIL: {_FAIL}")
        print(
            "Catatan: FAIL [5] bisa terjadi bila data batch tidak ada di DB;"
            " coba parameter lain atau periksa `DeriveWorker.derive_agen`."
        )
        return 1
    print("SEMUA VERIFIKASI LULUS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))