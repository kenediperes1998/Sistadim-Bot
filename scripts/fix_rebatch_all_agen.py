#!/usr/bin/env python3
"""Re-derive SEMUA agen agar `staging_master.batch_id` konsisten dengan
boundary `_is_cycle_boundary` di `src/services/derivasi.py`.

Konteks (data-driven dari live testing):
    Setelah patch `_is_cycle_boundary` (boundary = `total_invoice > 0`
    OR perubahan `jatuh_tempo`), seluruh `staging_master.batch_id` yang
    sudah ada di DB adalah hasil sinyal LAMA yang sparse
    (`piutang_berjalan=0`, `pb DROPS`, `status_invoice LUNAS→non`).

    Akibatnya over-segmentation:
      ACONG KIRIM: 162 batch untuk ~37 siklus  (4,4× seg)
      PAK OVRAL:   184 batch untuk ~9 siklus   (20,4× seg)
      SUNARDI:     143 batch untuk ~9 siklus   (15,9× seg)

    Verifikasi lama (`avg < 2` PER AGEN) MENYEMBUNYIKAN over-segmentation
    per customer. Contoh: ACONG GROUP avg agen = 3.60 (dianggap OK),
    padahal ACONG KIRIM sendiri avg ≈ 4,3 (702/162) — tetap cacat.

Aturan bisnis (C.3 — logika bisnis hanya di src/services):
    Script ini HANYA memanggil `DeriveWorker.derive_agen()`. Tidak ada
    logika batching di sini. Boundary detection, count-based fallback,
    dan settle FIFO semuanya di `derivasi.py` dan `invoice_service.py`.

Penggunaan:
    python -m scripts.fix_rebatch_all_agen                    # dry-run
    python -m scripts.fix_rebatch_all_agen --commit           # apply semua
    python -m scripts.fix_rebatch_all_agen --commit --agen "ACONG GROUP"
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine
from src.services.derive_worker import DeriveWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("fix_rebatch_all_agen")


# ============================================================
# Data helpers
# ============================================================
def list_agens(only: str | None = None) -> list[str]:
    if only:
        return [str(only).strip()]
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT DISTINCT nama_agen
              FROM transaksi.staging_master
             WHERE nama_agen IS NOT NULL
               AND nama_agen <> ''
             ORDER BY nama_agen
        """)).fetchall()
    return [str(r[0]) for r in rows]


def agen_stats(agen: str) -> dict:
    """Statistik batching agregat per agen."""
    with pg_engine.connect() as conn:
        row = conn.execute(text("""
            SELECT COUNT(*) AS n_rows,
                   COUNT(DISTINCT batch_id) AS n_batch
              FROM transaksi.staging_master
             WHERE nama_agen = :a
        """), {"a": agen}).fetchone()
    n_rows = int(row.n_rows or 0)
    n_batch = int(row.n_batch or 0)
    avg = round(n_rows / n_batch, 2) if n_batch else 0.0
    return {"agen": agen, "n_rows": n_rows, "n_batch": n_batch, "avg": avg}


def per_customer_stats(agen: str) -> dict[str, dict]:
    """Statistik batching per customer — deteksi over-segmentation lokal."""
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT nama_customer,
                   COUNT(*) AS n_rows,
                   COUNT(DISTINCT batch_id) AS n_batch
              FROM transaksi.staging_master
             WHERE nama_agen = :a
             GROUP BY nama_customer
             ORDER BY nama_customer
        """), {"a": agen}).fetchall()
    out: dict[str, dict] = {}
    for r in rows:
        n_rows = int(r.n_rows or 0)
        n_batch = int(r.n_batch or 0)
        avg = round(n_rows / n_batch, 2) if n_batch else 0.0
        out[str(r.nama_customer or "")] = {
            "n_rows": n_rows, "n_batch": n_batch, "avg": avg,
        }
    return out


def _is_suspicious(s: dict, *, min_rows: int = 5, min_avg: float = 2.0) -> bool:
    """Indikasi over-segmentation: banyak baris tapi avg < threshold."""
    return (
        s["n_rows"] >= min_rows
        and s["n_batch"] > 0
        and s["avg"] < min_avg
    )


# ============================================================
# Main
# ============================================================
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=(
            "Re-derive semua agen (force=True) agar batching konsisten "
            "dengan boundary `_is_cycle_boundary` di src/services/derivasi.py."
        ),
    )
    p.add_argument("--commit", action="store_true",
                   help="Apply re-derive (default: dry-run).")
    p.add_argument("--agen", default=None,
                   help="Batasi ke satu agen (nama persis).")
    p.add_argument("--verbose", "-v", action="store_true",
                   help="Tampilkan detail per-customer.")
    args = p.parse_args(argv)

    agens = list_agens(args.agen)
    log.info("Agen akan diproses: %d", len(agens))

    worker = DeriveWorker(pg_engine)
    total_ok = 0
    total_err = 0
    suspicious_before = 0
    suspicious_after = 0

    for agen in agens:
        before = agen_stats(agen)
        if before["n_rows"] == 0:
            log.info("  %-30s SKIP (tidak ada baris)", agen)
            continue

        log.info(
            "  %-30s SEBELUM rows=%-5d batch=%-4d avg=%.2f",
            agen, before["n_rows"], before["n_batch"], before["avg"],
        )

        pc_before = per_customer_stats(agen)
        for cust, s in pc_before.items():
            if _is_suspicious(s):
                suspicious_before += 1
                log.warning(
                    "    ⚠ customer %r: rows=%d batch=%d avg=%.2f "
                    "(indikasi over-segmentation)",
                    cust, s["n_rows"], s["n_batch"], s["avg"],
                )

        if not args.commit:
            log.info("    [DRY] akan di-derive (force=True).")
            continue

        try:
            result = worker.derive_agen(agen, force=True)
            total_ok += 1
        except Exception as exc:  # noqa: BLE001
            total_err += 1
            log.exception(
                "    ✗ derive_agen(%s) gagal: %s", agen, exc,
            )
            continue

        after = agen_stats(agen)
        log.info(
            "    → SESUDAH rows=%-5d batch=%-4d avg=%.2f termin=%s",
            after["n_rows"], after["n_batch"], after["avg"],
            result.get("termin_hari"),
        )

        pc_after = per_customer_stats(agen)
        for cust, s in pc_after.items():
            if _is_suspicious(s):
                suspicious_after += 1
                log.warning(
                    "    ⚠ customer %r MASIH over-segmented: "
                    "rows=%d batch=%d avg=%.2f",
                    cust, s["n_rows"], s["n_batch"], s["avg"],
                )

        if args.verbose:
            for cust in sorted(pc_after):
                b = pc_before.get(cust, {})
                a = pc_after[cust]
                log.info(
                    "      %-32s before batch=%-4d avg=%-5.2f → "
                    "after batch=%-4d avg=%-5.2f",
                    cust,
                    b.get("n_batch", 0), b.get("avg", 0.0),
                    a["n_batch"], a["avg"],
                )

    if args.commit:
        log.info("=" * 60)
        log.info(
            "SELESAI: %d agen ok, %d agen gagal.",
            total_ok, total_err,
        )
        log.info(
            "  Suspicious per-customer sebelum: %d, sesudah: %d",
            suspicious_before, suspicious_after,
        )
        log.info("=" * 60)
        log.info("Langkah berikutnya: jalankan verifikasi.")
        log.info("  python -m scripts.verify_batching_staging_master \"<AGEN>\"")
    else:
        log.info("DRY-RUN — gunakan --commit untuk menulis.")

    return 0 if total_err == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())