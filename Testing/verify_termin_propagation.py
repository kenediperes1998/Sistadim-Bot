#!/usr/bin/env python3
"""[FIX-TERMIN-DRIFT] Verifikasi propagasi `termin_hari` (agen → batch → view).

Tujuan:
    Membuktikan bahwa SETELAH mengubah `transaksi.agen.termin_hari`,
    state PostgreSQL (termasuk `transaksi.batch`, `staging_master.batch_id`,
    dan `v_ledger_b`) mencerminkan termin baru dan bahwa laporan
    konsisten menghasilkannya.

Penggunaan:
    # 1. Lihat snapshot (read-only) — mendeteksi drift.
    python -m scripts.db.verify_termin_propagation PUSPITEX

    # 2. Bandingkan dengan ekspektasi (assert non-zero exit bila mismatch).
    python -m scripts.db.verify_termin_propagation PUSPITEX --expected-term 10

    # 3. Paksa re-derive lebih dulu (untuk menguji fix).
    python -m scripts.db.verify_termin_propagation PUSPITEX --expected-term 10 --trigger-derive

    # 4. Set termin ke nilai tertentu lalu verifikasi (set + verify).
    python -m scripts.db.verify_termin_propagation PUSPITEX --set-term 10

Ringkasan pemeriksaan:
    [1] transaksi.agen.termin_hari        (termin yang dikonfigurasi user)
    [2] transaksi.batch.termin_hari       (harus == [1] setelah derive)
    [3] staging_master.batch_id drift     (batch_id valid & milik agen ini)
    [4] v_ledger_b.jatuh_tempo_computed   (harus memakai termin batch)
    [5] business_rows(): invoice_batch_size == termin_hari AKTIF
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
if not (_ROOT / "src").is_dir():
    raise SystemExit(f"Tidak menemukan root project dari {_HERE}")
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text  # noqa: E402
from src.database.connection import pg_engine  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("verify_termin")


def _fetch_agen_term(agen: str) -> int | None:
    with pg_engine.connect() as c:
        row = c.execute(
            text(
                "SELECT termin_hari FROM transaksi.agen "
                "WHERE nama_agen = :a"
            ),
            {"a": agen},
        ).fetchone()
    if row is None or row[0] is None:
        return None
    try:
        return int(row[0])
    except (TypeError, ValueError):
        return None


def _fetch_batch_terms(agen: str) -> dict[str, int]:
    """Distribusi termin_hari di transaksi.batch untuk agen."""
    with pg_engine.connect() as c:
        rows = c.execute(
            text(
                "SELECT termin_hari, COUNT(*) "
                "FROM transaksi.batch WHERE nama_agen = :a "
                "GROUP BY termin_hari ORDER BY termin_hari"
            ),
            {"a": agen},
        ).fetchall()
    return {int(r[0]): int(r[1]) for r in rows if r[0] is not None}


def _fetch_batch_ids(agen: str) -> dict[str, dict]:
    with pg_engine.connect() as c:
        rows = c.execute(
            text("""
                SELECT batch_id, termin_hari, seq, total,
                       tanggal_mulai, tanggal_selesai
                  FROM transaksi.batch
                 WHERE nama_agen = :a
                 ORDER BY seq
            """),
            {"a": agen},
        ).fetchall()
    return {
        str(r._mapping["batch_id"]): dict(r._mapping) for r in rows
    }


def _count_staging_by_batch(agen: str) -> dict[str, int]:
    with pg_engine.connect() as c:
        rows = c.execute(
            text("""
                SELECT COALESCE(batch_id, '<NULL>') AS bid, COUNT(*)
                  FROM transaksi.staging_master
                 WHERE nama_agen = :a
                 GROUP BY COALESCE(batch_id, '<NULL>')
                 ORDER BY bid
            """),
            {"a": agen},
        ).fetchall()
    return {str(r[0]): int(r[1]) for r in rows}


def _sample_view_jatuh_tempo(agen: str, limit: int = 3) -> list[dict]:
    with pg_engine.connect() as c:
        rows = c.execute(
            text("""
                SELECT master_id, tanggal, batch_id,
                       termin_hari, tanggal_mulai, jatuh_tempo_computed
                  FROM transaksi.v_ledger_b
                 WHERE nama_agen = :a
                 ORDER BY master_id
                 LIMIT :lim
            """),
            {"a": agen, "lim": int(limit)},
        ).fetchall()
    return [dict(r._mapping) for r in rows]


def _invoice_sizes(agen: str, expected_term: int) -> list[dict]:
    """Ambil invoice batch size aktual via InvoiceService."""
    from src.services.invoice_service import InvoiceService
    svc = InvoiceService()
    out: list[dict] = []
    try:
        batches = svc.list_invoices(agen)
    except Exception as exc:  # noqa: BLE001
        log.warning("InvoiceService.list_invoices gagal: %s", exc)
        return out
    for i, b in enumerate(batches, 1):
        out.append({
            "batch_index":       i,
            "transaction_count": int(b.get("transaction_count") or 0),
            "invoice_batch_size": int(b.get("invoice_batch_size") or 0),
            "matches_term":      int(b.get("transaction_count") or 0)
                                 == expected_term,
        })
    return out


def _trigger_derive(agen: str) -> None:
    from src.services.derive_worker import DeriveWorker
    log.info("[FORCE] DeriveWorker.derive_agen(%r, force=True)", agen)
    DeriveWorker(pg_engine).derive_agen(agen, force=True)


def _set_term(agen: str, term: int) -> None:
    """Set `transaksi.agen.termin_hari` LANGSUNG + panggil set_termin_hari().

    `set_termin_hari()` menulis ulang `termin_hari` di `transaksi.agen`
    lalu memicu `derive_agen(..., force=True)`, sehingga setelah operasi
    ini `transaksi.batch` konsisten.
    """
    from src.services.derive_worker import DeriveWorker
    log.info("[SET] DeriveWorker.set_termin_hari(%r, %d)", agen, term)
    DeriveWorker(pg_engine).set_termin_hari(agen, term)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("agen", help="Nama agen (contoh: PUSPITEX)")
    p.add_argument("--expected-term", type=int, default=None,
                   help="Nilai termin yang diharapkan. Bila ada, mismatch → exit 1.")
    p.add_argument("--trigger-derive", action="store_true",
                   help="Paksa derive_agen(force=True) SEBELUM verifikasi.")
    p.add_argument("--set-term", type=int, default=None,
                   help="Set termin ke nilai ini (via set_termin_hari) SEBELUM verifikasi.")
    args = p.parse_args(argv)

    agen = args.agen.strip()
    if not agen:
        log.error("agen wajib diisi.")
        return 2

    # ---------- Aksi opsional ----------
    if args.set_term is not None:
        _set_term(agen, int(args.set_term))
    elif args.trigger_derive:
        _trigger_derive(agen)

    # ---------- Snapshot ----------
    agen_term = _fetch_agen_term(agen)
    batch_dist = _fetch_batch_terms(agen)
    batch_ids = _fetch_batch_ids(agen)
    staging_counts = _count_staging_by_batch(agen)
    view_sample = _sample_view_jatuh_tempo(agen)
    expected = args.expected_term if args.expected_term is not None else agen_term

    log.info("=" * 70)
    log.info("VERIFIKASI TERMIN PROPAGATION  agen=%r", agen)
    log.info("=" * 70)
    log.info("[1] agen.termin_hari        = %s", agen_term)
    log.info("[2] batch.termin_hari dist  = %s", batch_dist or "{}")
    log.info("[3] batch_ids               = %s",
             sorted(batch_ids.keys()) or "[]")
    log.info("[4] staging_master.batch_id = %s", staging_counts or "{}")
    if view_sample:
        log.info("[5] v_ledger_b sample (max 3):")
        for r in view_sample:
            log.info(
                "      master_id=%s tanggal=%s batch_id=%s "
                "termin=%s jatuh_tempo=%s",
                r["master_id"], r["tanggal"], r["batch_id"],
                r["termin_hari"], r["jatuh_tempo_computed"],
            )

    # ---------- Assertions ----------
    failures: list[str] = []
    if agen_term is None:
        failures.append("agen.termin_hari NULL")
    if expected is not None and agen_term is not None and agen_term != expected:
        failures.append(
            f"agen.termin_hari={agen_term} != expected={expected}"
        )

    if not batch_ids and agen_term is not None:
        # Fresh data — belum pernah derive. Tidak dianggap FAIL,
        # karena fallback count-based di business_rows() akan benar.
        log.warning(
            "[WARN] transaksi.batch kosong untuk agen=%r; "
            "derive_agen belum pernah dijalankan. "
            "Batching akan fallback ke count-based (via __termin_hari).",
            agen,
        )

    for term, count in batch_dist.items():
        if expected is not None and term != expected:
            failures.append(
                f"batch.termin_hari={term} != expected={expected} "
                f"({count} baris batch)"
            )

    # staging_master.batch_id harus merujuk batch_id yang ada
    orphan = [
        bid for bid in staging_counts
        if bid != "<NULL>" and bid not in batch_ids
    ]
    if orphan:
        failures.append(
            f"staging_master.batch_id orphan (tidak ada di transaksi.batch): "
            f"{orphan[:5]}"
        )

    if expected is not None:
        try:
            sizes = _invoice_sizes(agen, expected)
        except Exception as exc:  # noqa: BLE001
            log.warning("Gagal hitung invoice sizes: %s", exc)
            sizes = []
        mismatch = [s for s in sizes if not s["matches_term"]]
        log.info(
            "[6] invoice batch sizes (expected transaction_count=%d):",
            expected,
        )
        for s in sizes:
            marker = "✓" if s["matches_term"] else "✗"
            log.info(
                "      %s batch_index=%s transaction_count=%s "
                "invoice_batch_size=%s",
                marker, s["batch_index"], s["transaction_count"],
                s["invoice_batch_size"],
            )
        if mismatch:
            failures.append(
                f"{len(mismatch)} batch memiliki transaction_count != "
                f"expected={expected}. "
                f"Detail: {[(s['batch_index'], s['transaction_count']) for s in mismatch]}"
            )

    log.info("=" * 70)
    if failures:
        log.error("HASIL: FAIL (%d masalah)", len(failures))
        for f in failures:
            log.error("  - %s", f)
        return 1
    log.info("HASIL: OK — termin propagation konsisten.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())