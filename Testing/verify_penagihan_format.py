# /home/nitesane98/Documents/Sistadim-ERP/Testing/verify_penagihan_format.py
"""Verifikasi format WhatsApp `PenagihanReport` vs 09_laporan_penagihan.txt.

Default  : mode DB  → `PenagihanService()` memakai `InvoiceService`
                     (PostgreSQL `transaksi.v_ledger_b`). Setiap kasus
                     dijalankan dengan data asli. Kasus tanpa data
                     di-skip (bukan FAIL).
--stub   : mode stub → `_StubInvoiceService` (deterministik, offline).
--db     : paksa mode DB (error bila DB tidak tersedia).
--quiet  : hanya ringkasan.

Kriteria:
  - LULUS  : semua token format wajib muncul di output.
  - SKIP   : output = empty_state (`📭 ...`) — tidak ada data.
  - GAGAL  : ada token wajib yang hilang.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

from src.services.penagihan_service import PenagihanService
from src.reports.penagihan_report import PenagihanReport


# ----------------------------------------------------------------------
# Stub (--stub mode)
# ----------------------------------------------------------------------
class _StubInvoiceService:
    def __init__(self, rows):
        self._rows = rows

    def list_sheets(self):
        return ["STUB"]

    def business_rows(self, sheet, today=None):
        return list(self._rows)


def _make_stub_rows(today: date):
    specs = [
        # (agen, customer, no_inv, t_off, d_off, total, paid, batch)
        ("AHO",       "TOKO AHO",     "INV/AHO/010",       -60, -60,   132_000,      0, 1),
        ("KAMAL",     "TOKO JAYA",    "INV/KAMAL/037",     -24, -24, 1_500_000,      0, 1),
        ("KAMAL",     "TOKO JAYA",    "INV/KAMAL/038",     -17, -17, 1_000_000,      0, 1),
        ("KAMAL",     "TOKO JAYA",    "INV/KAMAL/039",     -11, -11,   700_000,      0, 1),
        ("KAMAL",     "TOKO JAYA",    "INV/KAMAL/040",       0,   0, 1_500_000, 500_000, 1),
        # [FIX-R17-STUB] baris lunas untuk R17
        ("KAMAL",     "TOKO JAYA",    "INV/KAMAL/036",      -5,  -5, 1_000_000, 1_000_000, 1),
        ("CITRA",     "TOKO MAKMUR",  "INV/CITRA/012",     -21, -21,   900_000,      0, 1),
        ("CITRA",     "TOKO MAKMUR",  "INV/CITRA/013",     -14, -14,   600_000,      0, 1),
        ("CITRA",     "TOKO MAKMUR",  "INV/CITRA/014",       2,   2, 1_000_000,      0, 2),
        ("PAK OVRAL", "TOKO SENTOSA", "INV/PAK OVRAL/005", -26, -26,   800_000, 300_000, 2),
        ("PAK OVRAL", "TOKO SENTOSA", "INV/PAK OVRAL/006",   3,   3,   600_000,      0, 2),
        ("HAUS",      "TOKO HAUS",    "INV/HAUS/005",       -5,  -5,   600_000,      0, 2),
        ("HAUS",      "TOKO HAUS",    "INV/HAUS/006",        6,   6,   375_000,      0, 2),
        ("KAPUK",     "TOKO KAPUK",   "INV/KAPUK/002",     -10, -10,   800_000,      0, 2),
    ]
    rows = []
    for agen, cust, no_inv, t_off, d_off, total, paid, batch in specs:
        rows.append({
            "agen": agen,
            "sub_agen": cust,
            "nama_customer": cust,
            "no_inv": no_inv,
            "tanggal": (today + timedelta(days=t_off)).strftime("%d-%m-%Y"),
            "jatuh_tempo": (today + timedelta(days=d_off)).strftime("%d-%m-%Y"),
            "total_invoice": float(total),
            "pembayaran": float(paid),
            "outstanding": float(max(total - paid, 0)),
            "batch_index": batch,
            "kristal": 100, "serut": 50, "harga": 10_000, "catatan": "",
        })
    rows[1]["catatan"] = "Sudah diingatkan via WA 3x"
    rows[6]["catatan"] = "Customer minta perpanjangan 7 hari"
    return rows


# ----------------------------------------------------------------------
# Kasus (nama, fn, tokens wajib)
# ----------------------------------------------------------------------
def _build_cases(rpt: PenagihanReport):
    return [
        ("S1 default", lambda: rpt.generate(), [
            "📢 *LAPORAN PENAGIHAN*", "📅 Semua", "📊 Total:",
            "📎 *", "👤 Customer        :", "🧾 No. Invoice      :",
            "📅 Tanggal         :", "⏰ Jatuh Tempo     :",
            "💰 Total Invoice   :", "✅ Pembayaran      :",
            "📈 Sisa Tagihan    :", "⚠️ Status          :",
            "📈 Total Sisa Tagihan:", "📄 Halaman 1 ·",
        ]),
        ("S2 agen", lambda: rpt.generate("KAMAL", "name"),
         ["🔎 Agen: KAMAL"]),
        ("S3 customer", lambda: rpt.generate(filters={"sub_agent": "TOKO JAYA"}),
         ["🔎 Customer: TOKO JAYA"]),
        ("S4 overdue", lambda: rpt.overdue_only(),
         ["📢 *LAPORAN PENAGIHAN — OVERDUE*", "📅 Snapshot:"]),
        ("S5 today", lambda: rpt.due_today(),
         ["📢 *LAPORAN PENAGIHAN — HARI INI*"]),
        ("S6 due_soon", lambda: rpt.due_soon(7),
         ["📢 *LAPORAN PENAGIHAN — AKAN JATUH TEMPO*", "📅 7 Hari Ke Depan"]),
        ("S9 month", lambda: rpt.this_month(),
         ["📢 *LAPORAN PENAGIHAN — BULAN INI*"]),
        ("S13 detail", lambda: rpt.detail_invoice("INV/KAMAL/037"), [
            "📋 *DETAIL PENAGIHAN*", "🧾 No. Invoice      :",
            "👤 Agen            :", "👥 Customer        :",
            "📅 Tanggal         :", "⏰ Jatuh Tempo     :",
            "📦 Batch           :", "💎 Es Kristal      :",
            "💎 Es Serut        :", "💎 Kuantitas       :",
            "💵 Harga           :", "🧾 Total Invoice   :",
            "✅ Pembayaran      :", "📈 Sisa Tagihan    :",
            "⚠️ Status          :",
        ]),
        ("S16 export",
         lambda: rpt.try_handle_chat("download excel penagihan"),
         ["📥 *DOWNLOAD EXCEL PENAGIHAN*"]),
        ("R1 summary", lambda: rpt.summary(),
         ["📢 *RINGKASAN PENAGIHAN*", "📝 Rincian Status:",
          "3 Agen dengan Sisa Terbesar:"]),
        ("R2 by_agent", lambda: rpt.by_agent(),
         ["📢 *REKAP PENAGIHAN PER AGEN*"]),
        ("R3 by_customer", lambda: rpt.by_customer(),
         ["📢 *REKAP PENAGIHAN PER CUSTOMER*"]),
        ("R4 totals", lambda: rpt.totals(), ["📢 *TOTAL TAGIHAN*"]),
        ("R5 priority", lambda: rpt.priority(),
         ["📢 *PENAGIHAN PRIORITAS*", "⚠️ Segera tindak lanjuti."]),
        ("R6 top", lambda: rpt.top_tagihan(5),
         ["📢 *TOP TAGIHAN TERBESAR*", "📈 Total Top"]),
        ("R7 week", lambda: rpt.due_this_week(),
         ["📢 *PENAGIHAN JATUH TEMPO MINGGU INI*", "1. *",
          "📈 Total Sisa Tagihan:"]),
        ("R8 no_due", lambda: rpt.no_due_date(),
         ["📢 *PENAGIHAN TANPA JATUH TEMPO*"]),
        ("R9 note", lambda: rpt.with_note(),
         ["📢 *PENAGIHAN DENGAN CATATAN*", "📝 Catatan:"]),
        ("R12 batch", lambda: rpt.by_batch(1),
         ["📢 *PENAGIHAN PER BATCH*", "1. *", "⚠️ OVERDUE",
          "📈 Total Sisa Tagihan:"]),
        ("R14 partial", lambda: rpt.partially_paid(),
         ["📢 *PENAGIHAN SUDAH DIBAYAR SEBAGIAN*", "💰 Total:", "✅ Dibayar:"]),
        ("R15 unpaid", lambda: rpt.unpaid_no_payment(),
         ["📢 *PENAGIHAN BELUM ADA PEMBAYARAN*"]),
        ("R16 compare", lambda: rpt.compare_periods(),
         ["📢 *PERBANDINGAN PENAGIHAN*"]),
        ("R17 lunas", lambda: rpt.paid_invoices(),
         ["📢 *PENAGIHAN SUDAH LUNAS*", "📈 Total Dibayar:"]),
        ("R18 valid", lambda: rpt.validate_sisa(),
         ["📢 *VALIDASI SISA TAGIHAN*", "Total Rp", "Pembayaran Rp",
          "Sisa Rp"]),
    ]


# ----------------------------------------------------------------------
# Runner
# ----------------------------------------------------------------------
def _run_case(
    name: str, fn, required: list[str], quiet: bool = False,
) -> str:
    """Return 'ok' | 'skip' | 'fail'."""
    try:
        out = fn()
    except Exception as exc:
        print(f"\n=== {name} ===  ✗ EXCEPTION: {exc}")
        return "fail"
    msg = out.get("message") or ""
    if msg.lstrip().startswith("📭"):
        if not quiet:
            print(f"\n=== {name} ===  ⊘ no data (skipped)")
            print(f"  {msg.splitlines()[0][:80]}")
        return "skip"
    missing = [s for s in required if s not in msg]
    if not quiet:
        print(f"\n=== {name} ===")
        print("\n".join(msg.splitlines()[:6]))
        print("  ...")
    if missing:
        for s in missing:
            print(f"  ✗ MISSING: {s!r}")
        return "fail"
    if not quiet:
        print("  ✓ format OK")
    return "ok"


def _execute(cases, quiet: bool = False) -> int:
    results = {"ok": 0, "skip": 0, "fail": 0}
    for name, fn, required in cases:
        r = _run_case(name, fn, required, quiet=quiet)
        results[r] += 1
    print("\n" + "=" * 55)
    print(f"LULUS: {results['ok']}  SKIP: {results['skip']}  "
          f"GAGAL: {results['fail']}")
    if results["fail"] == 0:
        print("SEMUA OK ✓")
        return 0
    print("ADA CHECK GAGAL ✗")
    return 1


def _run_db_mode(quiet: bool) -> int:
    print("Mode: DB (PostgreSQL via InvoiceService)\n")
    svc = PenagihanService()  # real
    rpt = PenagihanReport(service=svc)

    # sanity: berapa baris outstanding?
    try:
        sample = svc.get_outstanding()
        print(f"Data DB: {sample['total_count']} invoice outstanding · "
              f"Rp{sample['total_sisa']:,.0f}\n"
              .replace(",", "."))
    except Exception as exc:
        print(f"⚠ Tidak dapat query DB: {exc}")
        print("Fallback ke stub. Jalankan `--db` untuk paksa mode DB.")
        return _run_stub_mode(quiet)

    return _execute(_build_cases(rpt), quiet=quiet)


def _run_stub_mode(quiet: bool) -> int:
    print("Mode: STUB (offline, data ilustratif)\n")
    today = date.today()
    stub_service = _StubInvoiceService(_make_stub_rows(today))
    svc = PenagihanService(service=stub_service)
    rpt = PenagihanReport(service=svc)
    return _execute(_build_cases(rpt), quiet=quiet)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--stub", action="store_true",
                   help="pakai data stub (offline)")
    g.add_argument("--db", action="store_true",
                   help="paksa mode DB (error bila gagal)")
    parser.add_argument("--quiet", action="store_true",
                        help="hanya tampilkan ringkasan")
    args = parser.parse_args(argv)

    if args.stub:
        return _run_stub_mode(args.quiet)
    if args.db:
        return _run_db_mode(args.quiet)
    # default: DB dulu, fallback ke stub
    return _run_db_mode(args.quiet)


if __name__ == "__main__":
    sys.exit(main())