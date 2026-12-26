#!/usr/bin/env python3
"""
Regenerasi invoice GRAHA/028 → GRAHA/033 dengan kode yang SUDAH dipatch.

Tujuan: membuktikan bahwa setelah patch boundary
(PIUTANG BERJALAN = 0 → potong batch), `InvoiceReport.export_excel()`
benar-benar menghasilkan file XLSX dengan:
  - Periode   : 01-10-2026 s.d. 10-10-2026
  - Total     : Rp8.393.000
  - Kristal   : 665
  - Serut     : 98

File lama `invoice_GRAHA_028.xlsx` adalah BUKTI BUG PRA-PATCH, tidak
diubah oleh skrip ini dan tidak akan pernah memuat angka yang benar
karena nomor batch bergeser setelah boundary diterapkan.

Pemakaian (dari root project):
  python Testing/regenerate_graha_invoice.py
  python Testing/regenerate_graha_invoice.py --sheet GRAHA --start 01-10-2026
  python Testing/regenerate_graha_invoice.py --out /tmp/invoice_fixed.xlsx
"""

from __future__ import annotations

# ======================================================================
# [FIX-SYSPATH] Bootstrap root project.
#
# Pola sama dengan scripts/db/fix_laporan_piutang.py:
# cari folder yang berisi direktori `src/` ke arah atas dari lokasi file.
# Tanpa ini, `from src.services.invoice_service import ...` gagal dengan
# ModuleNotFoundError saat skrip dijalankan dari direktori lain.
# ======================================================================
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE.parent
while _ROOT != _ROOT.parent and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
if not (_ROOT / "src").is_dir():
    raise SystemExit(
        f"Tidak menemukan root project (folder 'src/') dari {_HERE}. "
        "Jalankan skrip dari dalam repositori Sistadim-ERP."
    )
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


import argparse
import io
from datetime import date, datetime
from decimal import Decimal

try:
    from openpyxl import load_workbook
except ImportError:
    load_workbook = None


def _parse_date(value) -> date | None:
    text = str(value or "").strip()
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _find_batch_index(batches: list[dict], start_date: date) -> int | None:
    """Cari batch_index (1-based) yang tanggal awalnya = start_date."""
    for i, batch in enumerate(batches, 1):
        dates = batch.get("invoice_dates") or []
        first = _parse_date(dates[0]) if dates else None
        if first == start_date:
            return i
    return None


def _inspect_xlsx(data: bytes) -> dict:
    """Baca XLSX hasil export_excel() dan kembalikan ringkasan."""
    if load_workbook is None:
        return {
            "rows": [], "total": None, "kristal": None, "serut": None,
            "first": None, "last": None, "count": 0,
        }
    wb = load_workbook(io.BytesIO(data), data_only=True)
    ws = wb["Invoice"]

    rows: list[dict] = []
    total = Decimal("0")
    kristal = Decimal("0")
    serut = Decimal("0")
    for row in ws.iter_rows(min_row=3, values_only=True):
        if str(row[0] or "").strip().upper() == "TOTAL":
            break
        d = _parse_date(row[0])
        if d is None:
            continue
        k = Decimal(str(row[2] or 0))
        s = Decimal(str(row[3] or 0))
        j = Decimal(str(row[5] or 0))
        rows.append({"tanggal": d, "kristal": k, "serut": s, "jumlah": j})
        kristal += k
        serut += s
        total += j

    return {
        "rows": rows,
        "total": total,
        "kristal": kristal,
        "serut": serut,
        "first": rows[0]["tanggal"] if rows else None,
        "last": rows[-1]["tanggal"] if rows else None,
        "count": len(rows),
    }


def _load_invoice_modules():
    """Import modul produksi — ditempatkan di fungsi agar pesan error
    (mis. JWT_SECRET_KEY belum di-set) tampil sebagai pesan yang jelas,
    bukan stack trace panjang."""
    try:
        from src.services.invoice_service import InvoiceService
        from src.reports.invoice_report import InvoiceReport
    except RuntimeError as exc:
        # settings.py melempar RuntimeError untuk konfigurasi wajib yang
        # belum di-set (mis. JWT_SECRET_KEY < 32 karakter).
        raise SystemExit(
            f"Konfigurasi aplikasi belum lengkap: {exc}\n"
            "Pastikan file .env sudah ada di root project dan memuat "
            "JWT_SECRET_KEY (minimal 32 karakter), PG_DSN, dan "
            "OPENWA_API_KEY."
        ) from exc
    except ImportError as exc:
        raise SystemExit(
            f"Gagal mengimpor modul produksi: {exc}\n"
            "Jalankan skrip dari root project atau pastikan PYTHONPATH "
            "berisi root project."
        ) from exc
    return InvoiceService, InvoiceReport


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sheet", default="GRAHA")
    parser.add_argument(
        "--start", default="01-10-2026",
        help="Tanggal awal batch target (default: 01-10-2026).",
    )
    parser.add_argument(
        "--out", default="Testing/invoice_GRAHA_FIXED.xlsx",
        help="Lokasi file XLSX keluaran (relatif terhadap CWD).",
    )
    args = parser.parse_args(argv)

    start_date = _parse_date(args.start)
    if start_date is None:
        raise SystemExit(f"--start tidak valid: {args.start}")

    print(f"[INFO] Root project  : {_ROOT}")

    # --- 1. Pakai kode produksi yang sudah dipatch ---
    InvoiceService, InvoiceReport = _load_invoice_modules()

    service = InvoiceService()
    batches = service.list_invoices(args.sheet)
    if not batches:
        raise SystemExit(f"Tidak ada batch invoice untuk sheet {args.sheet!r}.")

    target_idx = _find_batch_index(batches, start_date)
    if target_idx is None:
        available = []
        for i, b in enumerate(batches, 1):
            dates = b.get("invoice_dates") or []
            if dates:
                available.append(f"#{i} mulai {dates[0]}")
        raise SystemExit(
            f"Tidak ada batch dengan tanggal awal {start_date}. "
            f"Batch tersedia: {', '.join(available[:10])} ..."
        )

    target_batch = batches[target_idx - 1]
    dates = target_batch.get("invoice_dates") or []
    print(f"[INFO] Sheet          : {args.sheet}")
    print(f"[INFO] Total batch    : {len(batches)}")
    print(f"[INFO] Batch target   : #{target_idx:02d}")
    print(f"[INFO] Periode        : {dates[0]} s.d. {dates[-1]}")
    print(f"[INFO] Jumlah transaksi: {target_batch.get('transaction_count')}")
    print(f"[INFO] Total (batch)  : {target_batch.get('total')}")

    # --- 2. Ekspor Excel dari kode yang dipatch ---
    report = InvoiceReport(service=service)
    xlsx_bytes = report.export_excel(
        sheet_name=args.sheet,
        batch_index=target_idx,
        only_unpaid=True,
        color=None,
    )

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = _ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(xlsx_bytes)
    print(f"\n[OK] File tersimpan  : {out_path.resolve()}")

    # --- 3. Verifikasi isi XLSX hasil patch ---
    summary = _inspect_xlsx(xlsx_bytes)
    print("\n[RINGKASAN FILE HASIL PATCH]")
    print(f"  Periode  : {summary['first']} s.d. {summary['last']}")
    print(f"  Rows     : {summary['count']}")
    print(f"  Kristal  : {summary['kristal']}")
    print(f"  Serut    : {summary['serut']}")
    print(f"  Total    : {summary['total']}")

    # Ekspektasi dari Informasi_Request01.txt — TIDAK diubah.
    assert summary["first"] == start_date, summary["first"]
    assert summary["last"] == date(2026, 10, 10), summary["last"]
    assert summary["kristal"] == Decimal("665"), summary["kristal"]
    assert summary["serut"] == Decimal("98"), summary["serut"]
    assert summary["total"] == Decimal("8393000"), summary["total"]

    print("\n[PASS] XLSX hasil patch berisi Rp8.393.000 untuk 01-10 s.d. 10-10.")
    print(
        f"[CATATAN] Nomor batch bergeser dari #28 (lama) ke "
        f"#{target_idx} (baru). File lama invoice_GRAHA_028.xlsx "
        "adalah bukti bug pra-patch; file ini adalah hasil patch."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())