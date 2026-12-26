#!/usr/bin/env python3
"""Verifikasi menyeluruh format InvoiceReport & DueDateReport.

Referensi:
  - 04_laporan_jatuh_tempo.txt
  - 07_laporan_invoice.txt

Mock service deterministik (tanggal RELATIF terhadap today) agar
hasil konsisten kapan pun dijalankan. Tidak menyentuh DB.

Jalankan:
    python -m Testing.verify_report_format

Exit code 0 = semua PASS.
"""
from __future__ import annotations

import re
import sys
from datetime import date, timedelta
from pathlib import Path

# Pastikan root project masuk sys.path.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.reports.invoice_report import InvoiceReport  # noqa: E402
from src.reports.laporan_duedate import DueDateReport  # noqa: E402


# ============================================================
# Mock service — data ilustratif deterministik.
# Tanggal RELATIF terhadap today.
# ============================================================
_TODAY = date.today()
_LAST_MONTH_MID = (
    _TODAY.replace(day=1) - timedelta(days=1)
).replace(day=15)

_MOCK_ROWS = [
    # Belum lunas, jatuh tempo = HARI INI
    {
        "no_inv": "INV/KAMAL/037", "sheet": "KAMAL", "agen": "KAMAL",
        "sub_agen": "TOKO JAYA", "nama_customer": "TOKO JAYA",
        "tanggal": _TODAY.isoformat(),
        "jatuh_tempo": _TODAY.isoformat(),
        "total_invoice": 1500000, "outstanding": 1500000,
        "pembayaran": 0, "status": "PERINGATAN",
        "kristal": 100, "serut": 50, "harga": 10000,
        "batch_index": 1, "catatan": "",
    },
    # Belum lunas, overdue 62 hari, dibuat bulan lalu
    {
        "no_inv": "INV/AHO/010", "sheet": "AHO", "agen": "AHO",
        "sub_agen": "TOKO AHO", "nama_customer": "TOKO AHO",
        "tanggal": _LAST_MONTH_MID.isoformat(),
        "jatuh_tempo": (_TODAY - timedelta(days=62)).isoformat(),
        "total_invoice": 132000, "outstanding": 132000,
        "pembayaran": 0, "status": "PERINGATAN",
        "kristal": 10, "serut": 2, "harga": 11000,
        "batch_index": 1, "catatan": "",
    },
    # Belum lunas, overdue 5 hari
    {
        "no_inv": "INV/CITRA/014", "sheet": "CITRA", "agen": "CITRA",
        "sub_agen": "TOKO MAKMUR", "nama_customer": "TOKO MAKMUR",
        "tanggal": _TODAY.isoformat(),
        "jatuh_tempo": (_TODAY - timedelta(days=5)).isoformat(),
        "total_invoice": 1000000, "outstanding": 1000000,
        "pembayaran": 0, "status": "PERINGATAN",
        "kristal": 70, "serut": 30, "harga": 10000,
        "batch_index": 1, "catatan": "",
    },
    # Belum lunas, TANPA jatuh tempo
    {
        "no_inv": "INV/HAUS/005", "sheet": "HAUS", "agen": "HAUS",
        "sub_agen": "TOKO HAUS", "nama_customer": "TOKO HAUS",
        "tanggal": _TODAY.isoformat(),
        "jatuh_tempo": None,
        "total_invoice": 600000, "outstanding": 600000,
        "pembayaran": 0, "status": "LANCAR",
        "kristal": 40, "serut": 20, "harga": 10000,
        "batch_index": 1, "catatan": "Belum diinput",
    },
    # SUDAH LUNAS
    {
        "no_inv": "INV/KAMAL/036", "sheet": "KAMAL", "agen": "KAMAL",
        "sub_agen": "TOKO JAYA", "nama_customer": "TOKO JAYA",
        "tanggal": _TODAY.isoformat(),
        "jatuh_tempo": (_TODAY - timedelta(days=3)).isoformat(),
        "total_invoice": 1000000, "outstanding": 0,
        "pembayaran": 1000000, "status": "LUNAS",
        "kristal": 80, "serut": 20, "harga": 10000,
        "batch_index": 1, "catatan": "",
    },
]


class _MockService:
    def list_sheets(self):
        return sorted({r["sheet"] for r in _MOCK_ROWS})

    def business_rows(self, sheet, **_):
        return [r for r in _MOCK_ROWS if r["sheet"] == sheet]


def _assert(name: str, cond: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}"
          + (f" — {detail}" if not cond else ""))
    return cond


SEP = "──────────"


# ============================================================
# Bagian 1 — 11 cek struktural dasar
# ============================================================
def verify_basic() -> bool:
    ok = True

    # 04 S1
    dd = DueDateReport(service=_MockService())
    out = dd.due_soon(days=30)["message"]
    ok &= _assert(
        "04 S1 header 2-baris tanpa separator",
        out.startswith("🧾 *INVOICE JATUH TEMPO*\n📅 30 Hari Ke Depan\n"),
        out.splitlines()[:3],
    )
    ok &= _assert(
        "04 S1 format baris kompak 'DD/MM/YYYY, INV/..., Rp. ...'",
        bool(re.search(
            r"^\d+\. \d{2}/\d{2}/\d{4}, INV/[^,]+, Rp\. [\d.]+$",
            out, re.MULTILINE,
        )),
        "no line matched",
    )
    ok &= _assert(
        "04 S1 baris tanpa jatuh tempo tanpa tanggal",
        "INV/HAUS/005" in out or "INV/KAMAL/037" in out,
        "no row",
    )

    # 04 S10
    out_empty = DueDateReport(
        service=_MockService(), lookahead_days=0,
    )._render_compact_list([], "INVOICE JATUH TEMPO", "Kosong")["message"]
    ok &= _assert(
        "04 S10 empty header + pesan",
        out_empty.startswith("🧾 *INVOICE JATUH TEMPO*\n📅 Kosong\n"),
        out_empty,
    )

    # 04 S11 trailing info
    out_s11 = dd.generate(parameter_type="tanpa_jatuh_tempo")["message"]
    ok &= _assert(
        "04 S11 trailing info 'Hubungi admin'",
        "Hubungi admin untuk melengkapi tanggal jatuh tempo." in out_s11,
        out_s11,
    )

    # 07 S9
    inv = InvoiceReport(service=_MockService())
    s9 = inv.summary()["message"]
    ok &= _assert(
        "07 S9 header 'RINGKASAN INVOICE' + snapshot",
        s9.startswith("🧾 *RINGKASAN INVOICE*\n📅 Snapshot:"),
        s9.splitlines()[:2],
    )
    ok &= _assert(
        "07 S9 ada 'Total Nilai' & 'Total Outstanding'",
        "Total Nilai" in s9 and "Total Outstanding" in s9,
        s9,
    )

    # 07 R1
    r1 = inv.top_invoices(limit=5)["message"]
    ok &= _assert(
        "07 R1 header 'INVOICE TERBESAR' + separator",
        r1.startswith("🧾 *INVOICE TERBESAR*\n📅 Snapshot:")
        and SEP in r1,
        r1.splitlines()[:3],
    )

    # 07 S10A
    detail = inv._render_grouped(
        [_MOCK_ROWS[0]], "LAPORAN INVOICE", "Kemarin (15-10-2026)",
    )["message"]
    ok &= _assert(
        "07 S10A header detail + blank sebelum 📎",
        "🧾 *LAPORAN INVOICE*" in detail
        and "──────────\n\n📎" in detail,
        detail.splitlines()[:6],
    )
    ok &= _assert(
        "07 S10A format 'Download Excel' tanpa padding",
        "*Download Excel*:" in detail,
        detail,
    )

    # 07 S11
    s11_empty = InvoiceReport._render_simple_list(
        [], "INVOICE JATUH TEMPO", "Overdue 0 · Hari ini 0",
    )["message"]
    ok &= _assert(
        "07 S11 empty menyertakan header",
        "🧾 *INVOICE JATUH TEMPO*" in s11_empty,
        s11_empty,
    )

    return ok


# ============================================================
# Bagian 2 — cek lanjutan per-skenario
# ============================================================
def verify_advanced() -> bool:
    inv = InvoiceReport(service=_MockService())
    dd = DueDateReport(service=_MockService())
    ok = True

    # 04 S2
    out = dd.outstanding()["message"]
    ok &= _assert(
        "04 S2 header 'OUTSTANDING INVOICE' + 'Belum Lunas'",
        out.startswith("🧾 *OUTSTANDING INVOICE*\n📅 Belum Lunas\n"),
        out.splitlines()[:2],
    )

    # 04 S3
    out = dd.due_today()["message"]
    ok &= _assert(
        "04 S3 header 'Hari Ini'",
        out.startswith("🧾 *INVOICE JATUH TEMPO*\n📅 Hari Ini\n"),
        out.splitlines()[:2],
    )

    # 04 S4
    out = dd.due_soon(days=7)["message"]
    ok &= _assert(
        "04 S4 header '7 Hari Ke Depan'",
        "📅 7 Hari Ke Depan" in out,
        out.splitlines()[:2],
    )

    # 04 S5
    out = dd.this_month()["message"]
    ok &= _assert(
        "04 S5 label 'Bulan Ini (<Month> <Year>)'",
        re.search(r"📅 Bulan Ini \([A-Z][a-z]+ \d{4}\)", out) is not None,
        out.splitlines()[:2],
    )

    # 04 S6
    out = dd.overdue()["message"]
    ok &= _assert(
        "04 S6 header 'INVOICE OVERDUE' + 'Sudah Lewat Jatuh Tempo'",
        out.startswith(
            "🧾 *INVOICE OVERDUE*\n📅 Sudah Lewat Jatuh Tempo\n"
        ),
        out.splitlines()[:2],
    )

    # 04 S11
    out = dd.without_due_date()["message"]
    ok &= _assert(
        "04 S11 header + 'Belum Di Input Admin'",
        out.startswith(
            "🧾 *INVOICE TANPA JATUH TEMPO*\n📅 Belum Di Input Admin\n"
        ),
        out.splitlines()[:2],
    )

    # 04 S12
    out = dd.summary()["message"]
    ok &= _assert(
        "04 S12 header 'RINGKASAN INVOICE JATUH TEMPO'",
        out.startswith(
            "🧾 *RINGKASAN INVOICE JATUH TEMPO*\n📅 Snapshot:"
        ),
        out.splitlines()[:2],
    )
    for needle in ("Overdue", "Hari Ini", "Akan Datang", "Top 3 Agen"):
        ok &= _assert(f"04 S12 ada '{needle}'", needle in out)

    # 07 S9 lengkap
    out = inv.summary()["message"]
    for needle in ("Total Invoice", "Total Nilai",
                   "Total Outstanding", "Total Lunas",
                   "Rincian Status", "3 Agen"):
        ok &= _assert(f"07 S9 ada '{needle}'", needle in out)

    # 07 R4
    out = inv.by_batch(batch_index=1)["message"]
    ok &= _assert(
        "07 R4 header 'INVOICE PER BATCH' + 'Batch 001'",
        "INVOICE PER BATCH" in out and "Batch 001" in out,
        out.splitlines()[:3],
    )
    ok &= _assert(
        "07 R4 ada 'Total Batch' & 'Total Outstanding'",
        "Total Batch" in out and "Total Outstanding" in out,
    )

    # 07 R6
    out = inv.overdue_only()["message"]
    ok &= _assert(
        "07 R6 header + 'hari lewat' + warning",
        "INVOICE OVERDUE" in out
        and "hari lewat" in out
        and "Segera lakukan penagihan" in out,
    )

    # 07 R7
    out = inv.no_due_date()["message"]
    ok &= _assert(
        "07 R7 header + 'Belum Di Input Admin' + info admin",
        "INVOICE TANPA JATUH TEMPO" in out
        and "Belum Di Input Admin" in out
        and "Hubungi admin" in out,
    )

    # 07 R8 (opsional, cek hanya bila ada catatan)
    out = inv.with_note()["message"]
    if "Catatan:" in out:
        ok &= _assert(
            "07 R8 separator antar item / penutup",
            out.count(SEP) >= 2,
            f"separator count={out.count(SEP)}",
        )

    # 07 R9
    out = inv.by_status("PERINGATAN")["message"]
    ok &= _assert(
        "07 R9 header 'INVOICE STATUS PERINGATAN'",
        "INVOICE STATUS PERINGATAN" in out and SEP in out,
    )

    # 07 R12
    out = inv.outstanding_by_agent()["message"]
    ok &= _assert(
        "07 R12 header + 'Total Outstanding' + 'Overdue'",
        "OUTSTANDING PER AGEN" in out
        and "Total Outstanding" in out
        and "Overdue" in out,
    )

    # 07 R13
    out = inv.due_this_month()["message"]
    ok &= _assert(
        "07 R13 header 'INVOICE JATUH TEMPO BULAN INI'",
        "INVOICE JATUH TEMPO BULAN INI" in out,
        out.splitlines()[:2],
    )

    # 07 R14
    out = inv.paid_invoices()["message"]
    ok &= _assert(
        "07 R14 header 'INVOICE SUDAH DIBAYAR'",
        "INVOICE SUDAH DIBAYAR" in out,
        out.splitlines()[:2],
    )

    # 07 R15
    out = inv.unpaid_no_payment()["message"]
    ok &= _assert(
        "07 R15 header 'INVOICE BELUM ADA PEMBAYARAN'",
        "INVOICE BELUM ADA PEMBAYARAN" in out,
        out.splitlines()[:2],
    )

    # 07 R19
    out = inv.latest_invoices(limit=5)["message"]
    ok &= _assert(
        "07 R19 header 'INVOICE TERBARU' + footer Total",
        "INVOICE TERBARU" in out and "Total" in out,
    )

    # 07 R20
    out = inv.compare_periods()["message"]
    for needle in ("PERBANDINGAN INVOICE", "Selisih Invoice",
                   "Selisih Nilai", "Status"):
        ok &= _assert(f"07 R20 ada '{needle}'", needle in out)

    return ok


def main() -> int:
    print("=" * 60)
    print("Verifikasi format InvoiceReport & DueDateReport")
    print(f"Mock today = {_TODAY.isoformat()}")
    print("=" * 60)
    ok_basic = verify_basic()
    print("-" * 60)
    print("Verifikasi lanjutan (per-skenario)")
    print("-" * 60)
    ok_adv = verify_advanced()
    print("=" * 60)
    ok = ok_basic and ok_adv
    print("HASIL:", "SEMUA PASS" if ok else "ADA FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())