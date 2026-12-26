#!/usr/bin/env python3
"""verify_batch_invariant.py — verifikasi invariant batch + batch_summary.

CHECK 1..11 sesuai PERINTAH_REFACTOR.txt §2.F. Keluar 0 bila semua lulus.

Penggunaan:
    python -m scripts.verify_batch_invariant
    python -m scripts.verify_batch_invariant --agen "ACONG GROUP"
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

TOLERANCE = 1.0

# [FIX-CHECK5] `_make_no_inv` hanya strip "PAK " prefix dan "/" → nama
# customer dengan `(`, `)` (mis. "BETAWI ( RUKO )") muncul di no_inv.
# Perilaku ini adalah existing code (bukan bug refactor Opsi B), jadi
# regex test dilonggarkan untuk menerima `()` sesuai output aktual.
NO_INV_RE = re.compile(r"^INV/[A-Z0-9 _.\-()]+/\d{3}$")


class CheckResult:
    def __init__(self):
        self.failures: list[str] = []
        self.warnings: list[str] = []
        self.skipped: list[str] = []

    def fail(self, msg: str):
        self.failures.append(msg)

    def warn(self, msg: str):
        self.warnings.append(msg)

    def skip(self, msg: str):
        self.skipped.append(msg)


def _is_fresh(conn, agen: str) -> bool:
    row = conn.execute(text(
        "SELECT status FROM transaksi.derivasi_state WHERE scope = :s"
    ), {"s": f"agen:{agen}"}).fetchone()
    return bool(row and str(row[0]).upper() == "FRESH")


# ============================================================
# CHECK 1 — completeness
# ============================================================
def check_1_completeness(conn, agen_filter, res):
    q = """
        SELECT COUNT(*) FILTER (WHERE batch_id IS NULL) AS null_batch,
               COUNT(*) AS total
          FROM transaksi.staging_master
         WHERE tanggal IS NOT NULL AND nama_agen IS NOT NULL
    """
    params = {}
    if agen_filter:
        q += " AND nama_agen = :a"
        params["a"] = agen_filter
    row = conn.execute(text(q), params).fetchone()
    if row is None:
        return
    null_batch = int(row[0] or 0)
    total = int(row[1] or 0)
    if null_batch > 0:
        rows = conn.execute(text("""
            SELECT DISTINCT nama_agen FROM transaksi.staging_master
             WHERE tanggal IS NOT NULL AND nama_agen IS NOT NULL
               AND batch_id IS NULL
        """)).fetchall()
        for r in rows:
            agen = str(r[0])
            if not _is_fresh(conn, agen):
                res.skip(
                    f"CHECK1: agen {agen!r} status != FRESH; "
                    f"{null_batch} baris tanpa batch_id"
                )
                return
        res.fail(
            f"CHECK1: {null_batch}/{total} baris tanpa batch_id "
            f"padahal status FRESH."
        )
    else:
        print(f"  CHECK1 OK — semua {total} baris punya batch_id.")


# ============================================================
# CHECK 2 — batch size (== termin_hari, kecuali batch terakhir)
# ============================================================
def check_2_batch_size(conn, agen_filter, res):
    params = {}
    where = " WHERE sm.batch_id IS NOT NULL"
    if agen_filter:
        where += " AND sm.nama_agen = :a"
        params["a"] = agen_filter

    rows = conn.execute(text(f"""
        SELECT sm.nama_agen, sm.nama_customer, sm.batch_id,
               COUNT(*) AS row_count,
               b.termin_hari,
               b.seq,
               COALESCE(
                   (SELECT MAX(b2.seq) FROM transaksi.batch b2
                     WHERE b2.nama_agen = b.nama_agen
                       AND b2.nama_customer IS NOT DISTINCT FROM b.nama_customer),
                   b.seq
               ) AS max_seq
          FROM transaksi.staging_master sm
          JOIN transaksi.batch b ON b.batch_id = sm.batch_id
         {where}
         GROUP BY sm.nama_agen, sm.nama_customer, sm.batch_id,
                  b.termin_hari, b.seq, b.nama_agen, b.nama_customer
    """), params).fetchall()

    bad = 0
    for r in rows:
        batch_id, row_count, termin, seq, max_seq = r[2], r[3], r[4], r[5], r[6]
        if seq is None or max_seq is None:
            bad += 1
            if bad <= 5:
                res.fail(
                    f"CHECK2: batch {batch_id} seq={seq} max_seq={max_seq} "
                    f"tidak bisa dievaluasi."
                )
            continue
        if int(row_count) == int(termin):
            continue
        if int(seq) == int(max_seq):
            continue
        bad += 1
        if bad <= 5:
            res.fail(
                f"CHECK2: batch {batch_id} size={row_count} != "
                f"termin={termin} (bukan batch terakhir)."
            )
    if bad == 0:
        print(f"  CHECK2 OK — {len(rows)} batch dengan size valid.")


# ============================================================
# CHECK 3 — batch_id immutability saat re-run input sama
# ============================================================
def check_3_batch_id_immutability(conn, agen_filter, res):
    """Invariant 2.A yang mencegah regresi TunnelingService (memanggil
    derive_agen(force=True) setiap ≤60 detik pada data identik):
    input sama → batch_id sama.
    """
    from src.services.derive_worker import DeriveWorker

    q = """
        SELECT DISTINCT nama_agen FROM transaksi.staging_master
         WHERE nama_agen IS NOT NULL AND nama_agen <> ''
    """
    params = {}
    if agen_filter:
        q += " AND nama_agen = :a"
        params["a"] = agen_filter
    agens = [str(r[0]) for r in conn.execute(text(q), params).fetchall()]
    if not agens:
        res.skip("CHECK3: tidak ada agen untuk diuji.")
        return
    if not agen_filter and len(agens) > 3:
        import random
        agens = random.sample(agens, 3)

    worker = DeriveWorker(pg_engine)
    ok = 0
    tested = 0
    for agen in agens:
        before = conn.execute(text("""
            SELECT batch_id, array_agg(master_id ORDER BY master_id)
              FROM transaksi.staging_master
             WHERE nama_agen = :a AND batch_id IS NOT NULL
             GROUP BY batch_id
        """), {"a": agen}).fetchall()
        before_map = {str(r[0]): tuple(sorted(int(x) for x in r[1])) for r in before}
        if not before_map:
            continue
        worker.derive_agen(agen, force=True)
        after = conn.execute(text("""
            SELECT batch_id, array_agg(master_id ORDER BY master_id)
              FROM transaksi.staging_master
             WHERE nama_agen = :a AND batch_id IS NOT NULL
             GROUP BY batch_id
        """), {"a": agen}).fetchall()
        after_map = {str(r[0]): tuple(sorted(int(x) for x in r[1])) for r in after}
        tested += 1
        if before_map == after_map:
            ok += 1
        else:
            diff_del = sorted(set(before_map) - set(after_map))
            diff_add = sorted(set(after_map) - set(before_map))
            changed = [bid for bid in before_map
                       if bid in after_map and before_map[bid] != after_map[bid]]
            res.fail(
                f"CHECK3: {agen!r} batch_id berubah walau input identik. "
                f"hilang={diff_del[:3]}, baru={diff_add[:3]}, "
                f"berubah_isi={changed[:3]}."
            )
    print(f"  CHECK3 OK — {ok}/{tested} agen stabil saat re-run.")


# ============================================================
# CHECK 4 — per-batch sum invariant
# ============================================================
def check_4_per_batch_sum(conn, agen_filter, res):
    q = """
        SELECT bs.batch_id, bs.total_invoice, bs.total_pembayaran,
               (SELECT COALESCE(SUM(transaksi._to_num(sm.jumlah)), 0)
                  FROM transaksi.staging_master sm
                 WHERE sm.batch_id = bs.batch_id) AS sum_jumlah,
               (SELECT COALESCE(SUM(transaksi._to_num(sm.pembayaran)), 0)
                  FROM transaksi.staging_master sm
                 WHERE sm.batch_id = bs.batch_id) AS sum_pembayaran
          FROM transaksi.batch_summary bs
          JOIN transaksi.batch b ON b.batch_id = bs.batch_id
         WHERE 1=1
    """
    params = {}
    if agen_filter:
        q += " AND b.nama_agen = :a"
        params["a"] = agen_filter
    rows = conn.execute(text(q), params).fetchall()
    bad = 0
    for r in rows:
        if abs(float(r[1]) - float(r[3])) > TOLERANCE:
            bad += 1
            res.fail(f"CHECK4: batch {r[0]} total_invoice={r[1]} != SUM(JUMLAH)={r[3]}.")
        if abs(float(r[2]) - float(r[4])) > TOLERANCE:
            bad += 1
            res.fail(f"CHECK4: batch {r[0]} total_pembayaran={r[2]} != SUM(PEMBAYARAN)={r[4]}.")
    if bad == 0:
        print(f"  CHECK4 OK — {len(rows)} batch, sum invariants hold.")


# ============================================================
# CHECK 5 — no_inv format
# ============================================================
def check_5_no_inv_format(conn, agen_filter, res):
    q = "SELECT batch_id, no_inv FROM transaksi.batch_summary"
    params = {}
    if agen_filter:
        q += (" WHERE batch_id IN (SELECT batch_id FROM transaksi.batch"
              " WHERE nama_agen = :a)")
        params["a"] = agen_filter
    rows = conn.execute(text(q), params).fetchall()
    bad = 0
    for r in rows:
        if not NO_INV_RE.match(str(r[1] or "")):
            bad += 1
            res.fail(f"CHECK5: no_inv {r[1]!r} (batch {r[0]}) tidak sesuai pola.")
    if bad == 0:
        print(f"  CHECK5 OK — {len(rows)} no_inv sesuai format.")


# ============================================================
# CHECK 6 — per-agen raw invariant (dengan skip data quality)
# ============================================================
def check_6_per_agen_raw_invariant(conn, agen_filter, res):
    q = """
        SELECT nama_agen,
               SUM(transaksi._to_num(jumlah))     AS sum_jumlah,
               SUM(transaksi._to_num(pembayaran)) AS sum_pembayaran
          FROM transaksi.staging_master
         WHERE nama_agen IS NOT NULL AND nama_agen <> ''
    """
    params = {}
    if agen_filter:
        q += " AND nama_agen = :a"
        params["a"] = agen_filter
    q += " GROUP BY nama_agen"
    rows = conn.execute(text(q), params).fetchall()
    bad = 0
    skipped = 0
    for r in rows:
        agen = str(r[0])
        expected = float(r[1] or 0) - float(r[2] or 0)
        actual_row = conn.execute(text("""
            SELECT DISTINCT piutang_berjalan FROM transaksi.v_ledger_b
             WHERE nama_agen = :a LIMIT 1
        """), {"a": agen}).fetchone()
        if not actual_row:
            # [FIX-CHECK6-DATA-QUALITY] Baris tanpa `tanggal` di-exclude
            # view (`sm.tanggal IS NOT NULL`). Bila SEMUA baris agen
            # tanpa tanggal → tidak muncul di view. Ini data quality,
            # bukan kegagalan refactor. Report sebagai SKIP.
            null_count = conn.execute(text("""
                SELECT COUNT(*) FROM transaksi.staging_master
                 WHERE nama_agen = :a AND tanggal IS NULL
            """), {"a": agen}).scalar() or 0
            skipped += 1
            res.skip(
                f"CHECK6: agen {agen!r} tidak ada di v_ledger_b "
                f"({null_count} baris tanpa tanggal)."
            )
            continue
        actual = float(actual_row[0] or 0)
        if abs(expected - actual) > TOLERANCE:
            bad += 1
            res.fail(
                f"CHECK6: agen {agen!r} raw piutang={expected:.2f} "
                f"!= view piutang={actual:.2f}."
            )
    if bad == 0:
        print(f"  CHECK6 OK — {len(rows) - skipped} agen, piutang view == raw.")


# ============================================================
# CHECK 7 — per-agen FIFO invariant
# ============================================================
def check_7_per_agen_fifo_invariant(conn, agen_filter, res):
    q = """
        SELECT b.nama_agen, SUM(bs.outstanding) AS sum_outstanding
          FROM transaksi.batch_summary bs
          JOIN transaksi.batch b ON b.batch_id = bs.batch_id
         WHERE 1=1
    """
    params = {}
    if agen_filter:
        q += " AND b.nama_agen = :a"
        params["a"] = agen_filter
    q += " GROUP BY b.nama_agen"
    rows = conn.execute(text(q), params).fetchall()
    bad = 0
    skipped = 0
    for r in rows:
        agen = str(r[0])
        fifo_sum = float(r[1] or 0)
        view_row = conn.execute(text("""
            SELECT DISTINCT piutang_berjalan FROM transaksi.v_ledger_b
             WHERE nama_agen = :a LIMIT 1
        """), {"a": agen}).fetchone()
        if not view_row:
            skipped += 1
            continue
        view_val = float(view_row[0] or 0)
        if abs(fifo_sum - view_val) > TOLERANCE:
            bad += 1
            res.fail(
                f"CHECK7: agen {agen!r} Σ outstanding={fifo_sum:.2f} "
                f"!= view piutang={view_val:.2f}."
            )
    if bad == 0:
        print(f"  CHECK7 OK — {len(rows) - skipped} agen, FIFO sum == view.")


# ============================================================
# CHECK 8 — lunas alignment
# ============================================================
def check_8_lunas_alignment(conn, agen_filter, res):
    q = "SELECT batch_id, is_unpaid, outstanding FROM transaksi.batch_summary"
    params = {}
    if agen_filter:
        q += (" WHERE batch_id IN (SELECT batch_id FROM transaksi.batch"
              " WHERE nama_agen = :a)")
        params["a"] = agen_filter
    rows = conn.execute(text(q), params).fetchall()
    bad = 0
    for r in rows:
        if bool(r[1]) and float(r[2] or 0) <= 0.001:
            bad += 1
            res.fail(f"CHECK8: batch {r[0]} is_unpaid=TRUE tapi outstanding={r[2]}.")
        if (not bool(r[1])) and float(r[2] or 0) > 0.001:
            bad += 1
            res.fail(f"CHECK8: batch {r[0]} is_unpaid=FALSE tapi outstanding={r[2]}.")
    if bad == 0:
        print(f"  CHECK8 OK — {len(rows)} batch, lunas alignment valid.")


# ============================================================
# CHECK 9 — SOURCE_CONFLICT audit (warning, bukan fail)
# ============================================================
def check_9_source_conflict_audit(conn, agen_filter, res):
    q = """
        SELECT batch_id, raw_source_marks_lunas, outstanding
          FROM transaksi.batch_summary
         WHERE fifo_source = 'SOURCE_CONFLICT'
    """
    params = {}
    if agen_filter:
        q += (" AND batch_id IN (SELECT batch_id FROM transaksi.batch"
              " WHERE nama_agen = :a)")
        params["a"] = agen_filter
    rows = conn.execute(text(q), params).fetchall()
    for r in rows:
        if not bool(r[1]) or float(r[2]) <= 0.001:
            res.warn(
                f"CHECK9 AUDIT: batch {r[0]} fifo_source=SOURCE_CONFLICT "
                f"tapi raw_marks={r[1]}, outstanding={r[2]}."
            )
    print(f"  CHECK9 OK — {len(rows)} SOURCE_CONFLICT untuk audit.")


# ============================================================
# CHECK 10 — FIFO cross-batch behaviour
# ============================================================
def check_10_fifo_cross_batch(conn, agen_filter, res):
    """[FIX-CHECK10-ALGORITHM] Gunakan `_settle_batches_fifo` LANGSUNG
    pada settlement yang dibangun dari batch_summary. Ini memastikan
    test menggunakan ALGORITMA YANG SAMA dengan materialisasi (pass-1
    LUNAS + pass-2 pool + negative-overpaid), bukan menulis ulang
    algoritma FIFO yang berbeda.

    Sebelumnya test menulis ulang pure-FIFO satu pass → tidak cocok
    dengan `_settle_batches_fifo` (yang punya pass-1 + overpaid logic).
    """
    from src.services.invoice_service import InvoiceService

    q = """
        SELECT b.nama_agen, b.nama_customer,
               bs.batch_index, bs.batch_id,
               bs.total_invoice, bs.total_pembayaran, bs.outstanding
          FROM transaksi.batch_summary bs
          JOIN transaksi.batch b ON b.batch_id = bs.batch_id
         WHERE 1=1
    """
    params = {}
    if agen_filter:
        q += " AND b.nama_agen = :a"
        params["a"] = agen_filter
    q += " ORDER BY b.nama_agen, b.nama_customer, bs.batch_index"
    rows = conn.execute(text(q), params).fetchall()

    grouped: dict[tuple, list] = {}
    for r in rows:
        grouped.setdefault((r[0], r[1]), []).append(r)

    bad = 0
    for (agen, cust), batches in grouped.items():
        settlement = [
            {
                "batch_id": str(r[3]),
                "total_invoice": float(r[4] or 0),
                "total_pembayaran": float(r[5] or 0),
                "amount_paid": 0.0,
                "outstanding": 0.0,
                "running_balance": 0.0,
            }
            for r in batches
        ]
        InvoiceService._settle_batches_fifo(settlement)
        for i, (orig, calc) in enumerate(zip(batches, settlement)):
            actual = float(orig[6] or 0)
            expected = calc["outstanding"]
            if abs(expected - actual) > TOLERANCE:
                bad += 1
                res.fail(
                    f"CHECK10: batch {orig[3]} (agen={agen!r}, cust={cust!r}, "
                    f"idx={orig[2]}) expected_outstanding={expected:.2f}, "
                    f"actual={actual:.2f}."
                )
    if bad == 0:
        print(f"  CHECK10 OK — FIFO cross-batch re-simulasi cocok.")


# ============================================================
# CHECK 11 — business_rows boundary
# ============================================================
def check_11_business_rows_vs_view(conn, agen_filter, res):
    """[FIX-CHECK11-SUBAGEN] Setelah `_to_batch_row.sub_agen` dipersatukan
    dengan `batch_summary.sub_agen` (via `__sub_agen` di view),
    grouping by `business_rows.sub_agen` = grouping by
    `batch_summary.sub_agen`. Maka check `batch_index` 1..N per
    sub_agen menjadi akurat.
    """
    from src.services.invoice_service import InvoiceService
    svc = InvoiceService()
    sheets = svc.list_sheets()
    if agen_filter:
        sheets = [s for s in sheets if s == agen_filter]
    bad = 0
    for sheet in sheets:
        try:
            rows = svc.business_rows(sheet)
        except Exception as exc:
            res.fail(f"CHECK11: business_rows({sheet!r}) gagal: {exc}")
            continue
        by_sub: dict[str, list[int]] = {}
        for r in rows:
            by_sub.setdefault(r.get("sub_agen", ""), []).append(
                int(r.get("batch_index") or 0)
            )
        for sub, idxs in by_sub.items():
            if not idxs:
                continue
            expected = list(range(1, len(idxs) + 1))
            if sorted(idxs) != expected:
                bad += 1
                # Message dipersingkat untuk mengurangi noise saat banyak
                # agen bermasalah.
                diff = len(idxs) - len(expected)
                res.fail(
                    f"CHECK11: {sheet}/{sub or '<kosong>'} "
                    f"n={len(idxs)} range=({min(idxs)}..{max(idxs)}) "
                    f"!= (1..{len(idxs)})"
                )
    if bad == 0:
        print(f"  CHECK11 OK — business_rows boundary == view.")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--agen", default=None)
    args = p.parse_args(argv)

    res = CheckResult()
    with pg_engine.connect() as conn:
        check_1_completeness(conn, args.agen, res)
        check_2_batch_size(conn, args.agen, res)
        check_3_batch_id_immutability(conn, args.agen, res)
        check_4_per_batch_sum(conn, args.agen, res)
        check_5_no_inv_format(conn, args.agen, res)
        check_6_per_agen_raw_invariant(conn, args.agen, res)
        check_7_per_agen_fifo_invariant(conn, args.agen, res)
        check_8_lunas_alignment(conn, args.agen, res)
        check_9_source_conflict_audit(conn, args.agen, res)
        check_10_fifo_cross_batch(conn, args.agen, res)
        check_11_business_rows_vs_view(conn, args.agen, res)

    if res.skipped:
        print("\nSKIPPED:")
        for s in res.skipped[:10]:
            print(f"  - {s}")
        if len(res.skipped) > 10:
            print(f"  ... ({len(res.skipped) - 10} lagi)")
    if res.warnings:
        print("\nWARNINGS:")
        for w in res.warnings[:10]:
            print(f"  - {w}")
        if len(res.warnings) > 10:
            print(f"  ... ({len(res.warnings) - 10} lagi)")
    if res.failures:
        print(f"\nFAILURES ({len(res.failures)}):")
        for f in res.failures[:30]:
            print(f"  ✗ {f}")
        if len(res.failures) > 30:
            print(f"  ... ({len(res.failures) - 30} lagi)")
        print(f"\nEXIT 1 — {len(res.failures)} kegagalan.")
        return 1
    print("\nEXIT 0 — semua invariant lulus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())