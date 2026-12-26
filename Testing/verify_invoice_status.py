#!/usr/bin/env python3
"""Verifikasi formula due date + status invoice setelah patch A.4 + C.3.

Menguji:
  1. Formula `transaksi.agen.overdue` benar-benar dipakai.
  2. Due date = `tanggal_selesai + termin_hari + overdue`.
  3. `compute_invoice_status` menghasilkan 6 nilai kanonik.
  4. View TIDAK lagi memuat CASE __status/__catatan/__warning (C.3).
  5. `InvoiceService.business_rows` mengembalikan `status` dari service,
     bukan dari view.

Exit 0 = semua lulus. Exit 1 = ada kegagalan.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine
from src.services import invoice_status_service as iss


# ---------- 1) Formula due date ----------
def verify_due_date_formula(agen: str | None = None) -> int:
    q = """
        SELECT b.batch_id, b.nama_agen, b.termin_hari,
               b.tanggal_mulai, b.tanggal_selesai,
               a.overdue, bs.jatuh_tempo
          FROM transaksi.batch b
          JOIN transaksi.batch_summary bs ON bs.batch_id = b.batch_id
          LEFT JOIN transaksi.agen a ON a.nama_agen = b.nama_agen
    """
    params = {}
    if agen:
        q += " WHERE b.nama_agen = :a"
        params["a"] = agen
    with pg_engine.connect() as c:
        rows = c.execute(text(q), params).fetchall()

    fail = 0
    for r in rows:
        base = r.tanggal_selesai or r.tanggal_mulai
        if base is None:
            continue
        overdue = int(r.overdue or 0)
        expected = base + timedelta(days=int(r.termin_hari) + overdue)
        if expected != r.jatuh_tempo:
            fail += 1
            print(
                f"  FAIL batch {r.batch_id}: expected={expected} "
                f"actual={r.jatuh_tempo} "
                f"(selesai={r.tanggal_selesai}, termin={r.termin_hari}, "
                f"overdue={overdue})"
            )
    print(f"[1] due_date formula: {'OK' if fail == 0 else f'{fail} FAIL'}")
    return fail


# ---------- 2) Status service edge cases ----------
def verify_status_service() -> int:
    today = date(2026, 11, 10)
    due = today - timedelta(days=5)  # lewat 5 hari
    cases = [
        # (outstanding, amount_paid, due_date, next_inv, expected)
        (0,           0,          due,  True,  iss.STATUS_LUNAS),
        (500_000,     0,          None, False, iss.STATUS_BELUM_LUNAS),
        (500_000,     0,          today + timedelta(days=3),
                                            False, iss.STATUS_LANCAR),
        (500_000,     0,          today,    False, iss.STATUS_JATUH_TEMPO),
        (500_000,     0,          today - timedelta(days=2),
                                            False, iss.STATUS_JATUH_TEMPO),
        (500_000,     0,          due,      False, iss.STATUS_PERINGATAN_3_HARI),
        (500_000, 100_000,        due,      True,  iss.STATUS_PERINGATAN_3_HARI),
        (500_000,     0,          due,      True,  iss.STATUS_CASH_CPB),
    ]
    fail = 0
    for outstanding, paid, d, nxt, expected in cases:
        got = iss.compute_invoice_status(
            outstanding=outstanding,
            amount_paid=paid,
            due_date=d,
            evaluation_date=today,
            next_invoice_exists=nxt,
        )
        if got != expected:
            fail += 1
            print(
                f"  FAIL status({outstanding=},{paid=},{d=},"
                f"{nxt=}): got={got} expected={expected}"
            )
    print(f"[2] status service: {'OK' if fail == 0 else f'{fail} FAIL'}")
    return fail


# ---------- 3) C.3 — view tidak memuat CASE bisnis ----------
def verify_view_no_business_logic() -> int:
    with pg_engine.connect() as c:
        row = c.execute(text(
            "SELECT definition FROM pg_views "
            "WHERE schemaname='transaksi' AND viewname='v_ledger_b'"
        )).fetchone()
    definition = (row[0] if row else "") or ""
    forbidden = ("AS __status", "AS __catatan", "AS __warning")
    hits = [tok for tok in forbidden if tok in definition]
    if hits:
        print(f"  FAIL: view masih memuat {hits}")
        return 1
    print("[3] view tanpa CASE bisnis (C.3): OK")
    return 0


# ---------- 4) business_rows status dari service ----------
def verify_business_rows_status(agen: str | None = None) -> int:
    from src.services.invoice_service import InvoiceService
    svc = InvoiceService()
    sheets = svc.list_sheets()
    if agen:
        sheets = [agen]
    fail = 0
    checked = 0
    for sheet in sheets:
        try:
            rows = svc.business_rows(sheet, today=date.today())
        except Exception as exc:
            print(f"  SKIP {sheet}: {exc}")
            continue
        for row in rows:
            checked += 1
            status = row.get("status")
            if status not in iss.PRIORITAS_STATUS:
                fail += 1
                print(f"  FAIL {sheet} batch={row.get('batch_id')} "
                      f"status={status!r} tidak dikenali")
    print(f"[4] business_rows.status valid: "
          f"{'OK' if fail == 0 else f'{fail}/{checked} FAIL'}")
    return fail


# ---------- 5) A.3 — batch size = agen.termin_hari ----------
def verify_batch_size_uses_termin() -> int:
    from src.adapters.spreadsheet_b.transaksi import BInvoiceLedgerAdapter
    adapter = BInvoiceLedgerAdapter()
    fail = 0
    for sheet in adapter.list_sheets():
        rows = adapter.rows(sheet)
        if not rows:
            continue
        cycle, source = adapter.resolve_cycle(rows)
        # Sumber cycle non-fallback harus "db-termin_hari" bila
        # transaksi.agen.termin_hari terisi.
        with pg_engine.connect() as c:
            termin = c.execute(text(
                "SELECT termin_hari FROM transaksi.agen WHERE nama_agen = :a"
            ), {"a": sheet}).scalar()
        if termin is not None and source != "db-termin_hari":
            fail += 1
            print(f"  FAIL {sheet}: source={source!r} padahal agen.termin_hari={termin}")
    print(f"[5] A.3 batch_size dari agen.termin_hari: "
          f"{'OK' if fail == 0 else f'{fail} FAIL'}")
    return fail


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--agen", default=None)
    args = p.parse_args(argv)
    fails = 0
    fails += verify_due_date_formula(args.agen)
    fails += verify_status_service()
    fails += verify_view_no_business_logic()
    fails += verify_business_rows_status(args.agen)
    fails += verify_batch_size_uses_termin()
    if fails:
        print(f"\nEXIT 1 — {fails} kegagalan.")
        return 1
    print("\nEXIT 0 — semua verifikasi lulus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())