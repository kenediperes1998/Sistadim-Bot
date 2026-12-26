#!/usr/bin/env python3
# /home/nitesane98/Documents/Sistadim-ERP/scripts/verify_report_integration.py
"""Verifikasi integrasi laporan ↔ transaksi.batch_summary (Opsi A).

Prinsip (C.1):
    - Membaca data via service yang ada (TIDAK menulis SQL sendiri untuk
      query bisnis — hanya SELECT count/sum untuk cross-check).
    - Membandingkan hasil antar-laporan.
    - MELAPORKAN selisih sebagai FAIL.

Cek yang dilakukan:
    [1] CustomerService.list_agent_summaries() vs business_rows() per agen
    [2] is_unpaid vs outstanding <= 1 (konsistensi flag FIFO)
    [3] business_rows() Σ outstanding vs batch_summary (SELECT sum)
    [4] InvoiceReport.list_due('outstanding') count vs business_rows
    [5] PiutangService.summary_per_sub_agent() vs business_rows(sub_agent)  ← OPSI A
    [6] ReceivableService.summary() vs business_rows (per sheet)            ← OPSI A
    [7] ReceivableService.summary().piutang_berjalan == .outstanding        ← OPSI A

Exit code 0 = semua konsisten; 1 = ada selisih.

Jalankan:
    python -m scripts.verify_report_integration
    python -m scripts.verify_report_integration --verbose
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text

from src.database.connection import pg_engine
from src.services.customer_service import CustomerService
from src.services.invoice_service import InvoiceService


_TOLERANCE_RP = 1.0  # Rp1


def _fmt(v: float) -> str:
    return f"Rp{v:,.0f}".replace(",", ".")


def _check(ok: bool, label: str, detail: str) -> int:
    mark = "[OK]  " if ok else "[FAIL]"
    print(f"  {mark} {label:<45} {detail}")
    return 0 if ok else 1


# ----------------------------------------------------------------------
# [1] Cross-check agen vs invoice per agen
# ----------------------------------------------------------------------
def verify_per_agen_against_invoice(verbose: bool = False) -> int:
    print("\n[1] Cross-check agen vs invoice per agen")
    today = date.today()
    svc_inv = InvoiceService()
    svc_cust = CustomerService(invoice_service=svc_inv)
    failures = 0

    try:
        agents = svc_cust.list_agent_summaries(today)
    except Exception as exc:
        print(f"  [ERROR] list_agent_summaries gagal: {exc}")
        return 1

    for ag in agents:
        name = ag["agen"]
        try:
            rows = svc_inv.business_rows(name, today=today)
        except Exception as exc:
            failures += 1
            print(f"  [ERROR] business_rows({name!r}) gagal: {exc}")
            continue

        sum_inv = sum(float(r.get("total_invoice") or 0) for r in rows)
        sum_pay = sum(float(r.get("pembayaran") or 0) for r in rows)
        sum_out = sum(float(r.get("outstanding") or 0) for r in rows)

        failures += _check(
            abs(sum_inv - ag["total_invoice"]) <= _TOLERANCE_RP,
            f"{name} total_invoice",
            f"agen={_fmt(ag['total_invoice'])} vs inv={_fmt(sum_inv)}",
        )
        failures += _check(
            abs(sum_pay - ag["total_pembayaran"]) <= _TOLERANCE_RP,
            f"{name} total_pembayaran",
            f"agen={_fmt(ag['total_pembayaran'])} vs inv={_fmt(sum_pay)}",
        )
        failures += _check(
            abs(sum_out - ag["sisa"]) <= _TOLERANCE_RP,
            f"{name} outstanding",
            f"agen={_fmt(ag['sisa'])} vs inv={_fmt(sum_out)}",
        )
        if verbose:
            print(f"       status_agen = {ag['status']}")

    return failures


# ----------------------------------------------------------------------
# [2] Konsistensi status vs is_unpaid
# ----------------------------------------------------------------------
def verify_status_consistency() -> int:
    print("\n[2] Konsistensi status vs is_unpaid")
    today = date.today()
    svc = InvoiceService()
    failures = 0
    checked = 0

    for sheet in svc.list_sheets():
        try:
            rows = svc.business_rows(sheet, today=today)
        except Exception as exc:
            failures += 1
            print(f"  [ERROR] business_rows({sheet}) gagal: {exc}")
            continue

        for r in rows:
            checked += 1
            outstanding = float(r.get("outstanding") or 0)
            total_inv = float(r.get("total_invoice") or 0)
            is_unpaid = bool(r.get("is_unpaid"))

            if total_inv <= _TOLERANCE_RP:
                failures += _check(
                    not is_unpaid,
                    f"{sheet}/{r.get('batch_id')} BUKAN_INVOICE",
                    f"is_unpaid={is_unpaid}",
                )
            elif outstanding <= _TOLERANCE_RP:
                failures += _check(
                    not is_unpaid,
                    f"{sheet}/{r.get('batch_id')} LUNAS/LEBIH_BAYAR",
                    f"outstanding={outstanding:.0f} is_unpaid={is_unpaid}",
                )
            else:
                failures += _check(
                    is_unpaid,
                    f"{sheet}/{r.get('batch_id')} UNPAID",
                    f"outstanding={outstanding:.0f} is_unpaid={is_unpaid}",
                )

    print(f"       ({checked} batch diperiksa)")
    return failures


# ----------------------------------------------------------------------
# [3] business_rows vs batch_summary (DB)
# ----------------------------------------------------------------------
def verify_batch_summary_aggregate() -> int:
    print("\n[3] Cross-check business_rows vs batch_summary (DB)")
    today = date.today()
    svc = InvoiceService()
    failures = 0

    for sheet in svc.list_sheets():
        try:
            rows = svc.business_rows(sheet, today=today)
        except Exception as exc:
            failures += 1
            print(f"  [ERROR] business_rows({sheet}): {exc}")
            continue

        sum_svc = sum(float(r.get("outstanding") or 0) for r in rows)

        try:
            with pg_engine.connect() as conn:
                row = conn.execute(text("""
                    SELECT COALESCE(SUM(bs.outstanding), 0)
                      FROM transaksi.batch_summary bs
                      JOIN transaksi.batch b USING (batch_id)
                     WHERE b.nama_agen = :a
                """), {"a": sheet}).fetchone()
            sum_db = float(row[0] if row else 0)
        except Exception as exc:
            failures += 1
            print(f"  [ERROR] query batch_summary({sheet}): {exc}")
            continue

        failures += _check(
            abs(sum_svc - sum_db) <= _TOLERANCE_RP,
            f"{sheet} Σ outstanding",
            f"svc={_fmt(sum_svc)} vs db={_fmt(sum_db)}",
        )

    return failures


# ----------------------------------------------------------------------
# [4] InvoiceReport.list_due vs business_rows
# ----------------------------------------------------------------------
def verify_invoice_report_aggregates() -> int:
    print("\n[4] InvoiceReport vs business_rows (aggregate outstanding)")
    from src.reports.invoice_report import InvoiceReport

    today = date.today()
    svc = InvoiceService()
    try:
        report = InvoiceReport(service=svc)
        result = report.list_due("outstanding", filters={})
    except Exception as exc:
        print(f"  [ERROR] InvoiceReport.list_due gagal: {exc}")
        return 1

    pag = result.get("compact_pagination") or {}
    total_report = int(pag.get("total") or 0)

    total_unpaid = 0
    sum_svc = 0.0
    for sheet in svc.list_sheets():
        try:
            for r in svc.business_rows(sheet, today=today):
                outstanding = float(r.get("outstanding") or 0)
                sum_svc += outstanding
                if outstanding > _TOLERANCE_RP:
                    total_unpaid += 1
        except Exception:
            continue

    failures = _check(
        total_report == total_unpaid,
        "list_due('outstanding') count",
        f"report={total_report} vs svc={total_unpaid}",
    )
    print(f"       Σ outstanding svc = {_fmt(sum_svc)}")
    return failures


# ----------------------------------------------------------------------
# [5] OPSI A — PiutangService vs business_rows per sub_agen
# ----------------------------------------------------------------------
def verify_piutang_vs_batch_summary() -> int:
    print("\n[5] Piutang (Opsi A) vs business_rows per sub_agen")
    from src.services.piutang_service import PiutangService

    svc_piutang = PiutangService()
    svc_inv = InvoiceService()
    failures = 0

    for sheet in svc_piutang.list_sheets():
        try:
            subs = svc_piutang.summary_per_sub_agent(sheet)
        except Exception as exc:
            failures += 1
            print(f"  [ERROR] summary_per_sub_agent({sheet}): {exc}")
            continue

        for sub in subs:
            sub_agen = sub["sub_agen"]
            piutang_reported = float(sub["piutang_berjalan"])
            count_reported = int(sub["invoice_count"])

            try:
                batches = svc_inv.business_rows(
                    sheet, sub_agent=sub_agen,
                )
                piutang_actual = sum(
                    float(b.get("outstanding") or 0) for b in batches
                )
                count_actual = len(batches)
            except Exception as exc:
                failures += 1
                print(
                    f"  [ERROR] business_rows({sheet}/{sub_agen}): {exc}"
                )
                continue

            failures += _check(
                abs(piutang_reported - piutang_actual) <= _TOLERANCE_RP,
                f"{sheet}/{sub_agen} piutang",
                f"piutang={_fmt(piutang_reported)} vs "
                f"batch_summary={_fmt(piutang_actual)}",
            )
            failures += _check(
                count_reported == count_actual,
                f"{sheet}/{sub_agen} invoice_count",
                f"reported={count_reported} vs actual={count_actual}",
            )

    return failures


# ----------------------------------------------------------------------
# [6] OPSI A — ReceivableService vs business_rows per sheet
# ----------------------------------------------------------------------
def verify_pendapatan_vs_batch_summary() -> int:
    print("\n[6] Pendapatan (Opsi A) vs business_rows per sheet")
    from src.services.pendapatan_service import ReceivableService

    svc_recv = ReceivableService()
    svc_inv = InvoiceService()
    failures = 0

    for sheet in svc_recv.list_sheets():
        try:
            summary = svc_recv.summary(sheet)
        except Exception as exc:
            failures += 1
            print(f"  [ERROR] summary({sheet}): {exc}")
            continue

        piutang_reported = float(summary.get("piutang_berjalan") or 0)
        outstanding_reported = float(summary.get("outstanding") or 0)

        try:
            batches = svc_inv.business_rows(sheet)
            piutang_actual = sum(
                float(b.get("outstanding") or 0) for b in batches
            )
        except Exception as exc:
            failures += 1
            print(f"  [ERROR] business_rows({sheet}): {exc}")
            continue

        failures += _check(
            abs(piutang_reported - piutang_actual) <= _TOLERANCE_RP,
            f"{sheet} piutang_berjalan",
            f"summary={_fmt(piutang_reported)} vs "
            f"batch_summary={_fmt(piutang_actual)}",
        )
        failures += _check(
            abs(outstanding_reported - piutang_reported) <= _TOLERANCE_RP,
            f"{sheet} piutang == outstanding",
            f"piutang={_fmt(piutang_reported)} vs "
            f"outstanding={_fmt(outstanding_reported)}",
        )

    return failures


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    print("=" * 78)
    print("VERIFIKASI INTEGRASI LAPORAN ↔ transaksi.batch_summary (Opsi A)")
    print("=" * 78)

    total_fail = 0
    total_fail += verify_per_agen_against_invoice(verbose=args.verbose)
    total_fail += verify_status_consistency()
    total_fail += verify_batch_summary_aggregate()
    total_fail += verify_invoice_report_aggregates()
    total_fail += verify_piutang_vs_batch_summary()
    total_fail += verify_pendapatan_vs_batch_summary()

    print("\n" + "=" * 78)
    if total_fail == 0:
        print("HASIL: SEMUA KONSISTEN (exit 0)")
        return 0
    print(f"HASIL: {total_fail} KETIDAKSESUAIAN (exit 1)")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())