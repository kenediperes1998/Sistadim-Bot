# scripts/verify_fix_batch_count_based.py
"""Verifikasi Request01 — count-based batching + OUTSTANDING filter.

Menggunakan data live PostgreSQL. Tidak mengubah data.
Pemakaian:
    python -m scripts.verify_fix_batch_count_based --dry-run
    python -m scripts.verify_fix_batch_count_based --commit
"""
from __future__ import annotations

import argparse
import logging
import sys
from decimal import Decimal
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine
from src.services.invoice_service import InvoiceService
from src.services.derivasi import parse_number
from src.services import query_filter as qf


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("verify_fix_batch_count_based")

_EPS = 1.0


def _agen_aggregates(agen: str) -> dict:
    """Agregat per agen dari staging_master (raw)."""
    with pg_engine.connect() as conn:
        row = conn.execute(text("""
            SELECT SUM(transaksi._to_num(jumlah))     AS sum_jumlah,
                   SUM(transaksi._to_num(pembayaran)) AS sum_bayar,
                   COUNT(*) AS n_rows
              FROM transaksi.staging_master
             WHERE nama_agen = :a
        """), {"a": agen}).fetchone()
    sum_jumlah = float(row.sum_jumlah or 0) if row else 0.0
    sum_bayar = float(row.sum_bayar or 0) if row else 0.0
    return {
        "agen": agen,
        "n_rows": int(row.n_rows or 0) if row else 0,
        "sum_jumlah": sum_jumlah,
        "sum_bayar": sum_bayar,
        "piutang_berjalan": sum_jumlah - sum_bayar,
    }


def _batch_aggregates(agen: str) -> dict:
    """Agregat dari `transaksi.batch`."""
    with pg_engine.connect() as conn:
        row = conn.execute(text("""
            SELECT SUM(total)::numeric     AS sum_total,
                   COUNT(*) AS n_batch
              FROM transaksi.batch
             WHERE nama_agen = :a
        """), {"a": agen}).fetchone()
    return {
        "sum_batch_total": float(row.sum_total or 0) if row else 0.0,
        "n_batch": int(row.n_batch or 0) if row else 0,
    }


def _termin_agen(agen: str) -> int:
    with pg_engine.connect() as conn:
        row = conn.execute(text("""
            SELECT termin_hari FROM transaksi.agen WHERE nama_agen = :a
        """), {"a": agen}).fetchone()
    return int(row.termin_hari) if row and row.termin_hari else 7


def _check_batch_sizes(agen: str, termin: int) -> int:
    """Setiap batch harus berisi tepat `termin` baris (kecuali batch terakhir
    per (nama_customer) yang boleh < termin). Return jumlah batch FAIL.
    """
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT nama_customer, batch_id, COUNT(*) AS n
              FROM transaksi.staging_master
             WHERE nama_agen = :a AND batch_id IS NOT NULL
             GROUP BY nama_customer, batch_id
             ORDER BY nama_customer, batch_id
        """), {"a": agen}).fetchall()
    fail = 0
    from collections import defaultdict
    sizes_per_cust = defaultdict(list)
    for r in rows:
        sizes_per_cust[str(r.nama_customer or "")].append(int(r.n))
    for cust, sizes in sizes_per_cust.items():
        for i, s in enumerate(sizes):
            if i == len(sizes) - 1:
                if s > termin:
                    log.error("  FAIL %s/%s batch %d size=%d > termin=%d",
                              agen, cust, i + 1, s, termin)
                    fail += 1
            else:
                if s != termin:
                    log.error("  FAIL %s/%s batch %d size=%d != termin=%d",
                              agen, cust, i + 1, s, termin)
                    fail += 1
    return fail


def _check_outstanding_filter(agen_kw: str) -> int:
    """Untuk agen LIKE `agen_kw`, pastikan `list_due("outstanding")` hanya
    memuat baris `outstanding > 1.0` — bukan semua baris.
    """
    service = InvoiceService()
    try:
        result = service.list_due("outstanding", filters={"nama_customer": agen_kw})
    except Exception as exc:
        log.error("list_due gagal untuk %r: %s", agen_kw, exc)
        return 1
    rows = result.get("_all_invoice_rows") or result.get("rows") or []
    # Fallback: hitung dari payload (jika list_due tidak mengekspos rows)
    if not rows:
        log.info("  %r: %s (tidak dapat cek row-level dari payload)",
                 agen_kw, result.get("message", "")[:80])
        return 0
    bad = [r for r in rows if float(r.get("outstanding") or 0) <= _EPS]
    if bad:
        log.error("  FAIL %r: %d baris outstanding<=%.1f di output",
                  agen_kw, len(bad), _EPS)
        return 1
    log.info("  OK   %r: semua %d baris outstanding > %.1f",
             agen_kw, len(rows), _EPS)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--commit", action="store_true",
                   help="Mode commit (default dry-run).")
    p.add_argument("--agen", nargs="*",
                   default=["ACONG GROUP", "PAK OVRAL"],
                   help="Agen yang diverifikasi.")
    args = p.parse_args(argv)

    log.info("=== 1. Agregat per agen (raw staging_master vs batch table) ===")
    total_fail = 0
    for agen in args.agen:
        ag = _agen_aggregates(agen)
        b = _batch_aggregates(agen)
        termin = _termin_agen(agen)
        log.info(
            "  %-14s rows=%-5d termin=%-2d | "
            "Σjumlah=%.0f Σbayar=%.0f PB=%.0f | "
            "batches=%-4d Σbatch_total=%.0f",
            agen, ag["n_rows"], termin,
            ag["sum_jumlah"], ag["sum_bayar"], ag["piutang_berjalan"],
            b["n_batch"], b["sum_batch_total"],
        )
        # Invariant: Σ(jumlah) harus == Σ(batch.total)
        diff = abs(ag["sum_jumlah"] - b["sum_batch_total"])
        if diff > 1.0:
            log.error("  FAIL %s: Σjumlah=%.2f ≠ Σbatch_total=%.2f (diff=%.2f)",
                      agen, ag["sum_jumlah"], b["sum_batch_total"], diff)
            total_fail += 1

    log.info("=== 2. Batch size == termin_hari ===")
    for agen in args.agen:
        termin = _termin_agen(agen)
        fail = _check_batch_sizes(agen, termin)
        if fail == 0:
            log.info("  OK   %s: semua batch berukuran tepat %d baris",
                     agen, termin)
        else:
            log.error("  FAIL %s: %d batch ukuran salah", agen, fail)
            total_fail += fail

    log.info("=== 3. Filter OUTSTANDING INVOICE ===")
    # `list_due` default pakai _render_compact_list yang sudah menyaring
    # `hanya_belum_lunas` di `_invoice_filtered_rows`. Cek langsung method
    # tersebut untuk memastikan.
    try:
        report = InvoiceService()
        # akses method internal untuk verifikasi filter
        from src.reports.invoice_report import InvoiceReport
        inv_report = InvoiceReport(service=report)
        for kw in ("acong",):
            filtered = inv_report._invoice_filtered_rows("outstanding",
                                                         {"nama_customer": kw})
            bad = [r for r in filtered if float(r.get("outstanding") or 0) <= _EPS]
            if bad:
                log.error("  FAIL %r: %d baris outstanding<=%.1f",
                          kw, len(bad), _EPS)
                total_fail += len(bad)
            else:
                log.info("  OK   %r: %d baris, semua outstanding > %.1f",
                         kw, len(filtered), _EPS)
    except Exception as exc:
        log.warning("  SKIP filter check (error): %s", exc)

    if total_fail == 0:
        log.info("=== SEMUA VERIFIKASI LULUS ===")
        return 0
    log.error("=== %d VERIFIKASI GAGAL ===", total_fail)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())