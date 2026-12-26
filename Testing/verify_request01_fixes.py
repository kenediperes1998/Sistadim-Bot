#!/usr/bin/env python3
"""Verifikasi perbaikan Informasi_Request01.txt.

Cakupan:
  A. Label UI: 'Invoice Terbit' (bukan 'Tanggal Terbit Invoice').
  B. Invoice Terbit = tanggal_selesai batch (bukan raw CATATAN JATUH TEMPO).
  C. Jatuh Tempo = Invoice Terbit + agen.duedate, fallback ke termin_hari.
  D. Batch dengan total_pembayaran >= total_invoice ⇒ outstanding = 0.

Jalankan:
    python -m scripts.verify_request01_fixes
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def cek_label_ui() -> int:
    """A. Literal label di source code."""
    import re
    path = _ROOT / "src" / "reports" / "invoice_report.py"
    src = path.read_text(encoding="utf-8")
    bad = re.findall(r'"Tanggal Terbit Invoice"', src)
    good = re.findall(r'"Invoice Terbit"', src)
    if bad:
        print(f"[FAIL A] Masih ada literal 'Tanggal Terbit Invoice': {len(bad)}")
        return 1
    if not good:
        print("[FAIL A] Tidak ada literal 'Invoice Terbit' di invoice_report.py")
        return 1
    print("[OK  A] Label 'Invoice Terbit' terpasang, 'Tanggal Terbit Invoice' bersih.")
    return 0


def cek_duedate_formula() -> int:
    """C. Source code memakai `duedate_hari` sebagai offset tunggal."""
    path = _ROOT / "src" / "services" / "derive_worker.py"
    src = path.read_text(encoding="utf-8")
    if "duedate_hari: int | None = None" not in src:
        print("[FAIL C] Signature duedate_hari belum nullable (None default).")
        return 1
    if "jt_offset_days = int(b.termin_hari)" not in src:
        print("[FAIL C] Fallback termin_hari tidak ada di formula jt.")
        return 1
    if "jt_offset_days = int(duedate_hari)" not in src:
        print("[FAIL C] Formula 'tanggal_selesai + duedate' tidak ada.")
        return 1
    print("[OK  C] Formula Jatuh Tempo = tanggal_selesai + duedate (fallback termin).")
    return 0


def cek_fifo_prepass() -> int:
    """D. _settle_batches_fifo punya pre-pass per-batch."""
    path = _ROOT / "src" / "services" / "invoice_service.py"
    src = path.read_text(encoding="utf-8")
    if "PRE-PASS" not in src:
        print("[FAIL D] Tidak ada marker PRE-PASS di _settle_batches_fifo.")
        return 1
    if "payment >= invoice - _AMOUNT_EPSILON" not in src:
        print("[FAIL D] Tidak ada perbandingan per-batch payment >= invoice.")
        return 1
    print("[OK  D] _settle_batches_fifo punya pre-pass per-batch.")
    return 0


def cek_tanggal_terbit_source() -> int:
    """B. `_to_batch_row` memakai __tanggal_akhir."""
    path = _ROOT / "src" / "services" / "invoice_service.py"
    src = path.read_text(encoding="utf-8")
    if 'd.get("__tanggal_akhir") or d.get("CATATAN JATUH TEMPO")' not in src:
        print("[FAIL B] `tanggal_terbit_invoice` bukan dari __tanggal_akhir.")
        return 1
    print("[OK  B] `tanggal_terbit_invoice` = __tanggal_akhir (fallback raw).")
    return 0


def cek_db_consistency() -> int:
    """Validasi live DB (bila data tersedia)."""
    # B1: Invoice Terbit = batch.tanggal_selesai untuk batch yang punya
    #     minimal 1 baris tanggal non-NULL.
    sql_inv_terbit = text("""
        SELECT b.batch_id, b.tanggal_selesai
          FROM transaksi.batch b
         WHERE b.tanggal_selesai IS NOT NULL
         LIMIT 5
    """)
    # B2: duedate offset (fallback ke termin_hari) konsisten untuk sample.
    sql_jt = text("""
        SELECT bs.batch_id, bs.jatuh_tempo,
               b.tanggal_selesai, b.termin_hari,
               a.duedate
          FROM transaksi.batch_summary bs
          JOIN transaksi.batch b USING (batch_id)
          LEFT JOIN transaksi.agen a ON a.nama_agen = b.nama_agen
         WHERE b.tanggal_selesai IS NOT NULL
         LIMIT 10
    """)
    # D: batch yang pembayaran >= invoice harus outstanding=0.
    sql_out = text("""
        SELECT bs.batch_id, bs.total_invoice, bs.total_pembayaran,
               bs.outstanding
          FROM transaksi.batch_summary bs
         WHERE bs.total_invoice > 0
           AND bs.total_pembayaran >= bs.total_invoice - 0.001
           AND bs.outstanding > 0.001
         LIMIT 10
    """)

    fail = 0
    with pg_engine.connect() as c:
        rows = c.execute(sql_inv_terbit).fetchall()
        print(f"[INFO B] sample batch tanggal_selesai tersedia: {len(rows)}")

        rows = c.execute(sql_jt).fetchall()
        for r in rows:
            ts, term, due, jt = (
                r.tanggal_selesai, int(r.termin_hari or 0),
                r.duedate, r.jatuh_tempo,
            )
            expected_days = int(due) if due is not None else term
            from datetime import timedelta
            expected = ts + timedelta(days=expected_days)
            if jt != expected:
                print(f"[FAIL C-DB] batch={r.batch_id} jt={jt} "
                      f"expected={expected} (ts={ts}, term={term}, duedate={due})")
                fail += 1

        rows = c.execute(sql_out).fetchall()
        for r in rows:
            print(f"[FAIL D-DB] batch={r.batch_id} "
                  f"inv={r.total_invoice} pay={r.total_pembayaran} "
                  f"outstanding={r.outstanding} (harus 0)")
            fail += 1

    if fail == 0:
        print("[OK  DB] Semua sample konsisten dengan formula baru.")
    return 0 if fail == 0 else 1


def main() -> int:
    rc = 0
    rc |= cek_label_ui()
    rc |= cek_tanggal_terbit_source()
    rc |= cek_duedate_formula()
    rc |= cek_fifo_prepass()
    rc |= cek_db_consistency()
    if rc == 0:
        print("\n[SELESAI] Semua verifikasi Informasi_Request01 LULUS.")
    else:
        print("\n[SELESAI] Ada verifikasi GAGAL — periksa output di atas.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())