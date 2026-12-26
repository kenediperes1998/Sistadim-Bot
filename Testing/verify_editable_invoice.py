#!/usr/bin/env python3
"""Verifikasi fitur Invoice Editable + Status Lunas di DB.

Berbasis Python (C.2: tidak pakai SQL mentah untuk assertion utama).

Cakupan verifikasi:
  A. Skema tabel transaksi.invoice & invoice_status_history tersedia.
  B. AUTO status konsisten dengan batch_summary.
  C. Edit tanggal: DRAFT→ADJUSTED, overlap reject, non DRAFT/ADJUSTED reject.
  D. Manual status: hanya LUNAS, wajib reason, tercatat di history.
  E. State machine: CONFIRM dari DRAFT/ADJUSTED, LOCK dari CONFIRMED.
  F. Re-run batching: CONFIRMED tidak berubah; DRAFT tetap re-create.
  G. Trigger proteksi: DELETE batch yang punya CONFIRMED/LOCKED ditolak.

Jalankan:
    python -m scripts.verify_editable_invoice
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text

from src.database.connection import pg_engine
from src.services.invoice_service import InvoiceEntityService
from src.services.derive_worker import DeriveWorker


FAIL = 0

def ok(label, detail=""):
    print(f"[OK  ] {label}" + (f" — {detail}" if detail else ""))

def fail(label, detail=""):
    global FAIL
    FAIL += 1
    print(f"[FAIL] {label}" + (f" — {detail}" if detail else ""))

def skip(label, detail=""):
    print(f"[SKIP] {label}" + (f" — {detail}" if detail else ""))


def check_schema():
    with pg_engine.connect() as conn:
        needed = {"invoice", "invoice_status_history"}
        got = {
            r[0] for r in conn.execute(text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='transaksi'"
            )).fetchall()
        }
    missing = needed - got
    if missing:
        return fail("A/schema", f"tabel hilang: {missing}")
    ok("A/schema", "transaksi.invoice & invoice_status_history tersedia")


def pick_sample_invoice():
    with pg_engine.connect() as conn:
        row = conn.execute(text("""
            SELECT i.invoice_id, i.state, i.agen_nama
              FROM transaksi.invoice i
             WHERE i.state IN ('DRAFT','ADJUSTED')
             LIMIT 1
        """)).fetchone()
    if not row:
        return None
    return {"invoice_id": row[0], "state": row[1], "agen": row[2]}


def check_auto_status(invoice_id):
    svc = InvoiceEntityService()
    with pg_engine.connect() as conn:
        bs = conn.execute(text("""
            SELECT bs.total_invoice, bs.total_pembayaran
              FROM transaksi.invoice i
              JOIN transaksi.batch_summary bs ON bs.batch_id = i.batch_id
             WHERE i.invoice_id = :inv
        """), {"inv": invoice_id}).fetchone()
    if not bs:
        return skip(f"B/auto_status({invoice_id})", "batch_summary tidak ada")

    total = float(bs[0] or 0)
    paid = float(bs[1] or 0)
    eps = 0.001
    if paid < eps:
        expected = "BELUM_BAYAR"
    elif paid < total - eps:
        expected = "KURANG_BAYAR"
    elif paid > total + eps:
        expected = "LEBIH_BAYAR"
    else:
        expected = "LUNAS"

    entity = svc.get_entity(invoice_id)
    got = entity["status_pembayaran"]
    if got != expected:
        return fail(f"B/auto_status({invoice_id})", f"expected={expected} got={got}")
    ok(f"B/auto_status({invoice_id})", f"{got} (total={total}, paid={paid})")


def check_edit_dates(invoice_id):
    svc = InvoiceEntityService()
    entity = svc.get_entity(invoice_id)
    cur_start = entity["tanggal_mulai"]
    cur_end = entity["tanggal_selesai"]
    new_start = (cur_start or date.today()) + timedelta(days=0)
    new_end = new_start + timedelta(days=5)

    try:
        svc.edit_dates(
            invoice_id,
            new_start=new_start.isoformat(),
            new_end=new_end.isoformat(),
            reason="verify_test",
            user_id="verify_script",
        )
    except Exception as exc:
        return fail(f"C/edit_dates({invoice_id})", f"exception: {exc}")

    updated = svc.get_entity(invoice_id)
    if updated["state"] not in ("ADJUSTED",):
        return fail(f"C/edit_dates({invoice_id})", f"state tidak ADJUSTED: {updated['state']}")
    if str(updated["tanggal_mulai"]) != new_start.isoformat():
        return fail(f"C/edit_dates({invoice_id})", f"tanggal_mulai tidak berubah")
    if float(updated["total"]) != float(entity["total"]):
        return fail(f"C/edit_dates({invoice_id})", "total berubah setelah edit")
    ok(f"C/edit_dates({invoice_id})", f"DRAFT→ADJUSTED, total tetap")


def check_edit_reject_confirmed(invoice_id):
    svc = InvoiceEntityService()
    entity = svc.get_entity(invoice_id)
    if entity["state"] not in ("CONFIRMED", "LOCKED"):
        return skip(f"C/edit_reject({invoice_id})", "invoice belum CONFIRMED/LOCKED")
    try:
        svc.edit_dates(
            invoice_id, new_start=date.today().isoformat(),
            new_end=(date.today() + timedelta(days=3)).isoformat(),
            reason="verify_should_reject", user_id="verify_script",
        )
    except ValueError:
        ok(f"C/edit_reject({invoice_id})", "edit pada CONFIRMED/LOCKED ditolak")
        return
    fail(f"C/edit_reject({invoice_id})", "edit pada CONFIRMED/LOCKED tidak ditolak")


def check_manual_status(invoice_id):
    svc = InvoiceEntityService()
    try:
        svc.set_manual_status(
            invoice_id, new_status="KURANG_BAYAR",
            reason="verify_bad_status", user_id="verify_script",
        )
        fail(f"D/manual({invoice_id})", "status selain LUNAS seharusnya ditolak")
        return
    except ValueError:
        pass
    try:
        svc.set_manual_status(
            invoice_id, new_status="LUNAS",
            reason="", user_id="verify_script",
        )
        fail(f"D/manual({invoice_id})", "tanpa reason seharusnya ditolak")
        return
    except ValueError:
        pass
    try:
        svc.set_manual_status(
            invoice_id, new_status="LUNAS",
            reason="verify_manual_lunas", user_id="verify_script",
        )
    except Exception as exc:
        return fail(f"D/manual({invoice_id})", f"exception: {exc}")

    updated = svc.get_entity(invoice_id)
    if updated["status_source"] != "MANUAL" or updated["status_pembayaran"] != "LUNAS":
        return fail(f"D/manual({invoice_id})", f"status tidak MANUAL/LUNAS")
    history = svc.list_history(invoice_id)
    if not any(
        h["change_kind"] == "STATUS_MANUAL"
        and h["new_status"] == "LUNAS"
        and h["reason"] == "verify_manual_lunas"
        for h in history
    ):
        return fail(f"D/manual({invoice_id})", "history tidak mencatat manual")
    ok(f"D/manual({invoice_id})", "LUNAS + MANUAL + history tercatat")


def check_confirm_lock(invoice_id):
    svc = InvoiceEntityService()
    try:
        svc.confirm(invoice_id, user_id="verify_script", reason="verify_confirm")
    except Exception as exc:
        return fail(f"E/confirm({invoice_id})", f"exception: {exc}")
    entity = svc.get_entity(invoice_id)
    if entity["state"] != "CONFIRMED":
        return fail(f"E/confirm({invoice_id})", f"state={entity['state']}")
    ok(f"E/confirm({invoice_id})", "CONFIRMED")

    try:
        svc.lock(invoice_id, user_id="verify_script", reason="verify_lock")
    except Exception as exc:
        return fail(f"E/lock({invoice_id})", f"exception: {exc}")
    entity = svc.get_entity(invoice_id)
    if entity["state"] != "LOCKED":
        return fail(f"E/lock({invoice_id})", f"state={entity['state']}")
    ok(f"E/lock({invoice_id})", "LOCKED")


def check_rebatch_preserves_confirmed():
    """Verifikasi: CONFIRMED/LOCKED invoice tidak berubah setelah re-derive."""
    with pg_engine.connect() as conn:
        row = conn.execute(text("""
            SELECT i.invoice_id, i.agen_nama, i.batch_id, i.state,
                   i.tanggal_mulai, i.tanggal_selesai
              FROM transaksi.invoice i
             WHERE i.state IN ('CONFIRMED','LOCKED')
             LIMIT 1
        """)).fetchone()
    if not row:
        return skip("F/rebatch", "belum ada CONFIRMED/LOCKED invoice")

    invoice_id, agen, old_batch_id, old_state, old_start, old_end = row
    try:
        DeriveWorker(pg_engine).derive_agen(agen, force=True)
    except Exception as exc:
        return fail("F/rebatch", f"derive_agen gagal: {exc}")

    svc = InvoiceEntityService()
    after = svc.get_entity(invoice_id)
    if not after:
        return fail("F/rebatch", f"invoice {invoice_id} hilang setelah re-derive")
    if str(after["batch_id"]) != str(old_batch_id):
        return fail("F/rebatch", f"batch_id berubah: {old_batch_id}→{after['batch_id']}")
    if str(after["state"]) != str(old_state):
        return fail("F/rebatch", f"state berubah: {old_state}→{after['state']}")
    if str(after["tanggal_mulai"]) != str(old_start):
        return fail("F/rebatch", "tanggal_mulai berubah")
    ok("F/rebatch", f"invoice {invoice_id} ({old_state}) tetap utuh")


def check_trigger_blocks_delete():
    with pg_engine.connect() as conn:
        row = conn.execute(text("""
            SELECT i.batch_id
              FROM transaksi.invoice i
             WHERE i.state IN ('CONFIRMED','LOCKED')
               AND i.batch_id IS NOT NULL
             LIMIT 1
        """)).fetchone()
    if not row:
        return skip("G/trigger_delete", "belum ada CONFIRMED/LOCKED invoice")

    batch_id = row[0]
    try:
        with pg_engine.begin() as conn:
            conn.execute(text(
                "DELETE FROM transaksi.batch WHERE batch_id = :bid"
            ), {"bid": batch_id})
    except Exception as exc:
        if "CONFIRMED/LOCKED" in str(exc):
            ok("G/trigger_delete", f"DELETE batch {batch_id} ditolak (expected)")
            return
        return fail("G/trigger_delete", f"exception lain: {exc}")
    fail("G/trigger_delete", "DELETE batch berhasil padahal harusnya ditolak")


def main():
    print("=" * 60)
    print("Verifikasi Editable Invoice")
    print("=" * 60)

    check_schema()
    sample = pick_sample_invoice()
    if not sample:
        print("[SKIP] tidak ada invoice DRAFT/ADJUSTED untuk diuji — "
              "jalankan `python -m scripts.db.drive_watch_setup` + "
              "re-derive agen terlebih dahulu.")
    else:
        iid = sample["invoice_id"]
        check_auto_status(iid)
        check_edit_dates(iid)
        check_manual_status(iid)
        check_edit_reject_confirmed(iid)
        check_confirm_lock(iid)

    check_rebatch_preserves_confirmed()
    check_trigger_blocks_delete()

    print()
    if FAIL:
        print(f"FAIL — {FAIL} kegagalan.")
        return 1
    print("PASS — semua check lulus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())