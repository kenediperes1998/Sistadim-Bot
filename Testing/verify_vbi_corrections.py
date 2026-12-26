"""Verifikasi koreksi VBI — jalankan setelah menerapkan patch 1-3.

Penggunaan (dari root project):
    python scripts/verify_vbi_corrections.py
"""
from __future__ import annotations

import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# [FIX-BOOTSTRAP] Pastikan project root ada di sys.path SEBELUM import src.*
# Alasan: `python scripts/verify_vbi_corrections.py` menambahkan
# `scripts/` (bukan root) ke sys.path. Pola ini sama dengan
# `scripts/db/sync_bidirectional.py`, `scripts/db/drive_watch_setup.py`, dsb.
# ---------------------------------------------------------------------------
_THIS_FILE = Path(__file__).resolve()
_PROJECT_ROOT = _THIS_FILE.parents[1]  # scripts/ → root
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

FAIL = 0


def _check(name, fn):
    global FAIL
    try:
        fn()
        print(f"[OK ] {name}")
    except Exception as exc:
        print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
        FAIL += 1


# ---------------------------------------------------------------
# 1. `_render_custom_range` tidak menabrak AttributeError
# ---------------------------------------------------------------
def check_render_custom_range():
    from src.reports.invoice_report import InvoiceReport
    rep = InvoiceReport()

    # Panggil langsung. Bila `_read_existing_termin` masih dipakai,
    # akan AttributeError. Bila tuple unpack salah, TypeError.
    result = rep.generate(
        "acong", "invoice_custom_range",
        filters={"start_date": "12-10-2026",
                 "end_date": "17-10-2026"},
    )
    assert isinstance(result, dict), "harus dict"
    assert result.get("status") == "SUCCESS", result.get("status")
    msg = str(result.get("message", ""))
    # Tidak ada data → diharapkan empty_state, bukan exception.
    # Bila ada data → diharapkan header "INVOICE ACONG".
    if "INVOICE ACONG" in msg.upper() or "Tidak ada transaksi" in msg:
        pass
    else:
        raise AssertionError(f"message tidak dikenali: {msg[:120]}")


# ---------------------------------------------------------------
# 2. `staging_rows_range` date-aware
# ---------------------------------------------------------------
def check_staging_rows_range_format():
    from src.services.invoice_service import InvoiceService
    svc = InvoiceService()

    # Panggil dengan format DD-MM-YYYY dan tanpa crash.
    # Bila agen tidak ada di DB → list kosong (sah).
    rows = svc.staging_rows_range(
        "ACONG GROUP", "12-10-2026", "17-10-2026",
    )
    assert isinstance(rows, list)

    # Tidak boleh salah-parse tanggal seperti TEXT comparison:
    # kita uji bahwa range lintas bulan pun tidak crash.
    rows2 = svc.staging_rows_range(
        "ACONG GROUP", "25-10-2026", "05-11-2026",
    )
    assert isinstance(rows2, list)

    # Negatif: range terbalik harus raise ValueError.
    try:
        svc.staging_rows_range("ACONG GROUP", "17-10-2026", "12-10-2026")
    except ValueError:
        pass
    else:
        raise AssertionError("range terbalik harus raise ValueError")


# ---------------------------------------------------------------
# 3. `_collect_export` tidak NameError (bila dipanggil)
# ---------------------------------------------------------------
def check_collect_export_no_nameerror():
    from src.reports.invoice_report import InvoiceReport
    rep = InvoiceReport()
    try:
        headers, rows = rep._collect_export(
            sheet_name="ACONG GROUP",
            batch_index=1,
        )
        print(f"      returned headers={len(headers)} rows={len(rows)}")
    except NameError as exc:
        raise AssertionError(f"NameError masih ada: {exc}")
    except (KeyError, ValueError) as exc:
        # Data tidak ada → acceptable.
        print(f"      expected data error: {type(exc).__name__}: {exc}")


# ---------------------------------------------------------------
# 4. Parse tetap konsisten (sanity — tidak boleh berubah)
# ---------------------------------------------------------------
def check_parser_regression():
    from src.services import query_filter as qf

    # ---------- Positif: harus dapat `invoice_custom_range` ----------
    positive = [
        "buatkan saya invoice agen acong dari tanggal "
        "12-10-2026 sampai dengan 17-10-2026",
        "bikin invoice acong 12/10/2026 s/d 17/10/2026",
    ]
    for raw in positive:
        got = qf.find_parameter(raw)
        assert got is not None, f"{raw!r} -> None (harus invoice_custom_range)"
        assert got[1] == "invoice_custom_range", (
            f"{raw!r} -> {got!r} (expected ptype=invoice_custom_range)"
        )
        assert got[0] == "acong", (
            f"{raw!r} -> parameter={got[0]!r} (expected 'acong')"
        )
    negative = [
        "laporan invoice hari ini",
        "invoice jatuh tempo",
        "laporan invoice agen kamal",
        "laporan invoice",
    ]
    for raw in negative:
        got = qf.find_parameter(raw)
        got_ptype = got[1] if got else None
        assert got_ptype != "invoice_custom_range", (
            f"REGRESI: {raw!r} -> {got!r} "
            f"(harus bukan invoice_custom_range)"
        )


for _name, _fn in [
    ("1. _render_custom_range (tidak AttributeError)", check_render_custom_range),
    ("2. staging_rows_range date-aware", check_staging_rows_range_format),
    ("3. _collect_export (tidak NameError)", check_collect_export_no_nameerror),
    ("4. parser regression", check_parser_regression),
]:
    _check(_name, _fn)

print()
if FAIL:
    print(f"FAIL: {FAIL} pemeriksaan gagal")
    sys.exit(1)
print("PASS: semua pemeriksaan lulus")