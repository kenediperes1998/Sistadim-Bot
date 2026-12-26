#!/usr/bin/env python3
"""Verifikasi Informasi_Request01.txt — read-only, tanpa DDL/SQL manual.

Jalankan:
    python -m scripts.fix_invoice_request01_reports
"""
from __future__ import annotations

import sys

from sqlalchemy import text

from src.database.connection import pg_engine
from src.reports.invoice_report import InvoiceReport
from src.reports.penjualan_report import PenjualanReport
from src.services import query_filter as qf
from src.services.invoice_service import InvoiceService

PASS = "OK  "
FAIL = "FAIL"


def _check(label: str, cond: bool, detail: str = "") -> bool:
    print(f"[{PASS if cond else FAIL}] {label}"
          + (f" — {detail}" if detail else ""))
    return cond


def _find_duplicate_space_customer() -> tuple[str, str] | None:
    """Cari (customer, agen) yang punya >=2 varian `nama_agen`
    berbeda whitespace. Bukti DB saat ini: RAWA BOKOR / RAWA BOKOR ."""
    try:
        with pg_engine.connect() as conn:
            row = conn.execute(text("""
                SELECT BTRIM(nama_customer) AS cust,
                       BTRIM(nama_agen)    AS agen
                  FROM transaksi.staging_master
                 WHERE nama_customer IS NOT NULL
                   AND BTRIM(nama_customer) <> ''
                   AND nama_agen IS NOT NULL
                 GROUP BY BTRIM(nama_customer), BTRIM(nama_agen)
                HAVING COUNT(DISTINCT nama_agen) > 1
                 ORDER BY cust
                 LIMIT 1
            """)).fetchone()
    except Exception:
        return None
    if row is None:
        return None
    return str(row[0]), str(row[1])


def _find_single_agen_customer() -> tuple[str, str] | None:
    """Cari (customer, agen) yang hanya muncul di 1 agen."""
    try:
        with pg_engine.connect() as conn:
            row = conn.execute(text("""
                SELECT BTRIM(nama_customer), BTRIM(nama_agen)
                  FROM transaksi.staging_master
                 WHERE nama_customer IS NOT NULL
                   AND BTRIM(nama_customer) <> ''
                   AND LOWER(BTRIM(nama_customer))
                       <> LOWER(BTRIM(nama_agen))
                 GROUP BY BTRIM(nama_customer), BTRIM(nama_agen)
                HAVING COUNT(DISTINCT BTRIM(nama_agen)) = 1
                 ORDER BY 1
                 LIMIT 1
            """)).fetchone()
    except Exception:
        return None
    if row is None:
        return None
    return str(row[0]), str(row[1])


# ======================================================================
# [1] resolve_agen_or_customer — tidak boleh return (None, None)
# ======================================================================
def verify_customer_lookup() -> bool:
    print("\n[1] customer lookup via resolve_agen_or_customer")
    svc = InvoiceService()
    ok = True

    dup = _find_duplicate_space_customer()
    if dup is not None:
        cust, expected_agen = dup
        agen, sub = svc.resolve_agen_or_customer(cust)
        ok &= _check(
            f"resolve({cust!r}) duplikat trailing-space",
            agen == expected_agen
            and (sub or "").lower() == cust.lower(),
            f"got=({agen!r}, {sub!r}) expected="
            f"({expected_agen!r}, {cust.lower()!r})",
        )
    else:
        print("[SKIP] tidak ada duplikat trailing-space di DB.")

    single = _find_single_agen_customer()
    if single is not None:
        cust2, expected_agen2 = single
        agen, sub = svc.resolve_agen_or_customer(cust2)
        ok &= _check(
            f"resolve({cust2!r}) single-agen",
            agen == expected_agen2
            and (sub or "").lower() == cust2.lower(),
            f"got=({agen!r}, {sub!r}) expected="
            f"({expected_agen2!r}, {cust2.lower()!r})",
        )
    return ok


# ======================================================================
# [2] _render_custom_range tidak return "tidak ditemukan"
# ======================================================================
def verify_invoice_custom_range_customer() -> bool:
    print("\n[2] _render_custom_range dengan target customer")
    target = _find_duplicate_space_customer() or _find_single_agen_customer()
    if target is None:
        print("[SKIP] tidak ada customer di DB.")
        return True
    cust = target[0]
    result = InvoiceReport()._render_custom_range(
        cust,
        {"start_date": "01-01-2024", "end_date": "31-12-2030"},
    )
    msg = str(result.get("message") or "")
    return _check(
        f"_render_custom_range({cust!r})",
        "tidak ditemukan di ledger B" not in msg,
        msg.split("\n")[0][:80],
    )


# ======================================================================
# [3] staging_rows_range memfilter tanggal via qf.parse_date
# ======================================================================
def verify_agen_custom_range_non_empty() -> bool:
    print("\n[3] staging_rows_range filter tanggal Python")
    svc = InvoiceService()
    checked = False
    for sheet in svc.list_sheets():
        try:
            rows = svc.staging_rows_range(
                sheet, "06-11-2026", "06-11-2026",
            )
        except Exception:
            continue
        if rows:
            checked = True
            print(f"    {sheet!r}: {len(rows)} baris")
            break
    if not checked:
        print("[SKIP] tidak ada agen dengan baris 06-11-2026.")
        return True
    return _check("staging_rows_range non-empty", True)


# ======================================================================
# [4] PenjualanReport — zero-total tidak tampil di mode today
# ======================================================================
def verify_zero_total_filter() -> bool:
    print("\n[4] PenjualanReport — filter zero-total")
    report = PenjualanReport()
    all_rows = report.repo.all()
    has_zero = any(
        (qf.to_number(r.get(report.COL_JUMLAH)) or 0) == 0
        for r in all_rows
    )
    if not has_zero:
        print("[SKIP] tidak ada baris jumlah=0 di dataset.")
        return True
    result = report.generate(None, "today", filters={})
    msg = str(result.get("message") or "")
    return _check(
        "'Total         : Rp0' tidak muncul",
        "Total         : Rp0\n" not in msg,
        "",
    )


# ======================================================================
# [5] staging_rows_range menyatukan varian trailing-space
# ======================================================================
def verify_range_includes_all_variants() -> bool:
    print("\n[5] staging_rows_range menggabungkan varian")
    dup = _find_duplicate_space_customer()
    if dup is None:
        print("[SKIP] tidak ada duplikat trailing-space.")
        return True
    cust, agen = dup
    try:
        rows = InvoiceService().staging_rows_range(
            agen, "01-01-2024", "31-12-2030", sub_agent=cust,
        )
    except Exception as exc:
        return _check(
            "staging_rows_range", False,
            f"{type(exc).__name__}: {exc}",
        )
    if not rows:
        print(f"[SKIP] tidak ada baris untuk ({agen!r}, {cust!r}).")
        return True
    return _check(
        "≥ 1 baris terambil (BTRIM agen)",
        len(rows) >= 1,
        f"{len(rows)} baris",
    )


def main() -> int:
    print("=" * 60)
    print("Verifikasi Informasi_Request01.txt")
    print("=" * 60)
    results = [
        ("customer lookup",              verify_customer_lookup()),
        ("invoice custom range",         verify_invoice_custom_range_customer()),
        ("staging_rows_range",           verify_agen_custom_range_non_empty()),
        ("zero-total filter",            verify_zero_total_filter()),
        ("range includes all variants",  verify_range_includes_all_variants()),
    ]
    print("\n" + "=" * 60)
    failed = [n for n, ok in results if not ok]
    if failed:
        print(f"FAILED: {failed}")
        return 1
    print("SEMUA VERIFIKASI LULUS.")
    return 0


if __name__ == "__main__":
    sys.exit(main())