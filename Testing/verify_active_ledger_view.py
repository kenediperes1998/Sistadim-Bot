#!/usr/bin/env python3
"""
verify_active_ledger_view.py
============================
Memverifikasi bahwa `transaksi.v_ledger_b` bersifat AKTIF — perubahan
`transaksi.agen.termin_hari` langsung tercermin di batching view TANPA
memanggil `DeriveWorker.derive_agen()`.

Strategi:
  1. Sisipkan fixture deterministik (1 agen + 12 baris staging_master)
     memakai `master_id` di ATAS `MAX(master_id)` yang ada, sehingga
     tidak berkonflik dengan data riil.
  2. Query view dengan termin=7 → 2 batch (7+5).
  3. UPDATE `agen.termin_hari=14` TANPA derive_agen → 1 batch (12).
  4. Set `duedate=21` → `jatuh_tempo_computed` mengikuti offset 21.
  5. Reset `duedate=NULL` → kembali ke `termin_hari_eff`.
  6. Tandai satu baris mid-stream `LUNAS` → boundary memecah batch.
  7. Rollback seluruh perubahan — data riil tidak tersentuh.

[FIX-VERIFY-FIXTURE-COLLISION] master_id fixture memakai offset
`MAX(master_id)+1` karena `100000..100011` sering sudah dipakai data
riil (derive_agen via IDENTITY). ON CONFLICT DO UPDATE hanya meng-
update `tanggal`, sehingga `nama_agen` tidak ikut ter-set → query
`WHERE nama_agen = ...` mengembalikan 0 baris.

Jalankan:
    python -m Testing.verify_active_ledger_view
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

from sqlalchemy import text
from src.database.connection import pg_engine


AGEN_NAME = "__VERIFY_ACTIVE_LEDGER__"
CUSTOMER_NAME = "__VERIFY_CUSTOMER__"
BASE_DATE = date(2026, 1, 1)
ROW_COUNT = 12


def _next_master_id(conn) -> int:
    """Ambil master_id bebas-konflik: MAX(master_id) + 1."""
    row = conn.execute(text(
        "SELECT COALESCE(MAX(master_id), 0) + 1 FROM transaksi.staging_master"
    )).fetchone()
    return int(row[0])


def _setup_fixture(conn) -> list[int]:
    """Sisipkan termin(7,14), agen(termin=7), dan 12 baris staging_master.

    Return list master_id fixture — dipakai test STEP 5.
    """
    # ---- 1. Termin 7 & 14 (FK target agen.termin_hari) ----
    conn.execute(text("""
        INSERT INTO transaksi.termin (kode, hari, deskripsi)
        VALUES (:k, :h, :d)
        ON CONFLICT (hari) DO NOTHING
    """), {"k": "NET7", "h": 7, "d": "Termin 7 hari"})
    conn.execute(text("""
        INSERT INTO transaksi.termin (kode, hari, deskripsi)
        VALUES (:k, :h, :d)
        ON CONFLICT (hari) DO NOTHING
    """), {"k": "NET14", "h": 14, "d": "Termin 14 hari"})

    # ---- 2. Agen dengan termin_hari=7 (upsert idempotent) ----
    conn.execute(text("""
        INSERT INTO transaksi.agen (nama_agen, termin_hari, termin_label, duedate)
        VALUES (:n, 7, '7 hari', NULL)
        ON CONFLICT (nama_agen) DO UPDATE
            SET termin_hari  = EXCLUDED.termin_hari,
                termin_label = EXCLUDED.termin_label,
                duedate      = NULL
    """), {"n": AGEN_NAME})

    # ---- 3. Bersihkan sisa fixture lama (idempotent) ----
    conn.execute(text(
        "DELETE FROM transaksi.staging_master WHERE nama_agen = :n"
    ), {"n": AGEN_NAME})

    # ---- 4. master_id bebas-konflik ----
    start = _next_master_id(conn)

    # ---- 5. Insert 12 baris (plain INSERT, tanpa ON CONFLICT) ----
    rows = []
    master_ids: list[int] = []
    for i in range(ROW_COUNT):
        mid = start + i
        tgl = BASE_DATE + timedelta(days=i)
        master_ids.append(mid)
        rows.append({
            "mid": mid,
            "tgl": tgl.isoformat(),      # 'YYYY-MM-DD'
            "ag":  AGEN_NAME,
            "cu":  CUSTOMER_NAME,
            "kr":  "1",
            "sr":  "0",
            "hr":  "1000",
            "jm":  "1000",
            "pbyr": "0",
        })
    conn.execute(text("""
        INSERT INTO transaksi.staging_master
            (master_id, tanggal, nama_agen, nama_customer,
             kristal, serut, harga, jumlah, pembayaran)
        VALUES
            (:mid, :tgl, :ag, :cu, :kr, :sr, :hr, :jm, :pbyr)
    """), rows)
    return master_ids


def _count_batches(conn) -> list[dict]:
    res = conn.execute(text("""
        SELECT DISTINCT batch_id, tanggal_mulai, tanggal_selesai, termin_hari
        FROM transaksi.v_ledger_b
        WHERE nama_agen = :n
        ORDER BY tanggal_mulai
    """), {"n": AGEN_NAME}).fetchall()
    return [dict(r._mapping) for r in res]


def _check_jatuh_tempo(conn) -> None:
    res = conn.execute(text("""
        SELECT tanggal_mulai, termin_hari, jatuh_tempo_computed, agen_duedate
        FROM transaksi.v_ledger_b
        WHERE nama_agen = :n
          AND tanggal_mulai IS NOT NULL
    """), {"n": AGEN_NAME}).fetchall()
    assert res, "Tidak ada baris ber-tanggal_mulai — fixture gagal?"
    for tm, th, jtc, dd in res:
        offset = int(dd if dd is not None else th)
        expected = tm + timedelta(days=offset)
        assert jtc == expected, (
            f"jatuh_tempo_computed salah: got={jtc}, expected={expected} "
            f"(tanggal_mulai={tm}, termin={th}, duedate={dd})"
        )


def _check_running_per_batch(conn) -> None:
    res = conn.execute(text("""
        SELECT batch_id, piutang_per_invoice
        FROM transaksi.v_ledger_b
        WHERE nama_agen = :n
        ORDER BY batch_id, master_id
    """), {"n": AGEN_NAME}).fetchall()
    by_batch: dict[str, list] = {}
    for bid, run in res:
        by_batch.setdefault(bid, []).append(run)
    for bid, runs in by_batch.items():
        expected = [1000.0 * (i + 1) for i in range(len(runs))]
        got = [float(x) for x in runs]
        assert got == expected, (
            f"running_total salah untuk batch {bid}: got={got}, "
            f"expected={expected}"
        )


def main() -> int:
    with pg_engine.connect() as conn:
        trans = conn.begin()
        try:
            print("[SETUP] Insert fixture...")
            master_ids = _setup_fixture(conn)
            print(f"  master_ids = {master_ids[0]}..{master_ids[-1]}")

            # ---------- STEP 1: termin=7 → 2 batch ----------
            print("\n[STEP 1] Query view dengan agen.termin_hari=7")
            conn.execute(text(
                "UPDATE transaksi.agen SET termin_hari=7 WHERE nama_agen=:n"
            ), {"n": AGEN_NAME})
            b7 = _count_batches(conn)
            print(f"  Batches: {len(b7)}")
            for b in b7:
                print(f"    {b['batch_id']} | {b['tanggal_mulai']} s/d "
                      f"{b['tanggal_selesai']} | termin={b['termin_hari']}")
            assert len(b7) == 2, (
                f"Harus 2 batch untuk 12 baris dengan termin 7, "
                f"didapat {len(b7)}"
            )
            assert str(b7[0]['batch_id']).startswith(f"{AGEN_NAME}-0001")
            assert str(b7[1]['batch_id']).startswith(f"{AGEN_NAME}-0002")
            _check_running_per_batch(conn)
            _check_jatuh_tempo(conn)
            print("  ✓ PASS (2 batch, termin=7)")

            # ---------- STEP 2: termin=14 → 1 batch, TANPA derive ----------
            print("\n[STEP 2] Ubah agen.termin_hari=14 — TANPA derive_agen()")
            conn.execute(text(
                "UPDATE transaksi.agen SET termin_hari=14 WHERE nama_agen=:n"
            ), {"n": AGEN_NAME})
            b14 = _count_batches(conn)
            print(f"  Batches: {len(b14)}")
            for b in b14:
                print(f"    {b['batch_id']} | {b['tanggal_mulai']} s/d "
                      f"{b['tanggal_selesai']} | termin={b['termin_hari']}")
            assert len(b14) == 1, (
                f"Harus 1 batch untuk 12 baris dengan termin 14, "
                f"didapat {len(b14)}"
            )
            assert int(b14[0]['termin_hari']) == 14, (
                f"termin_hari di view harus 14, didapat "
                f"{b14[0]['termin_hari']}"
            )
            _check_running_per_batch(conn)
            _check_jatuh_tempo(conn)
            print("  ✓ PASS (1 batch, termin=14, TANPA derive)")

            # ---------- STEP 3: duedate=21 override jatuh_tempo ----------
            print("\n[STEP 3] Set agen.duedate=21 — jatuh_tempo ikut berubah")
            conn.execute(text(
                "UPDATE transaksi.agen SET duedate=21 WHERE nama_agen=:n"
            ), {"n": AGEN_NAME})
            _check_jatuh_tempo(conn)
            row = conn.execute(text("""
                SELECT jatuh_tempo_computed, tanggal_mulai
                FROM transaksi.v_ledger_b
                WHERE nama_agen = :n AND tanggal_mulai IS NOT NULL
                LIMIT 1
            """), {"n": AGEN_NAME}).fetchone()
            assert row is not None
            jtc, tm = row
            assert jtc == tm + timedelta(days=21), (
                f"duedate=21 harus override: got={jtc}, expected="
                f"{tm + timedelta(days=21)}"
            )
            print(f"  ✓ PASS (jatuh_tempo = {tm} + 21 hari = {jtc})")

            # ---------- STEP 4: reset duedate → kembali ke termin ----------
            print("\n[STEP 4] Reset agen.duedate=NULL — kembali ke termin")
            conn.execute(text(
                "UPDATE transaksi.agen SET duedate=NULL WHERE nama_agen=:n"
            ), {"n": AGEN_NAME})
            _check_jatuh_tempo(conn)
            print("  ✓ PASS (duedate=NULL → pakai termin_hari_eff)")

            # ---------- STEP 5: boundary mid-stream ----------
            print("\n[STEP 5] Tandai baris ke-5 sebagai boundary (LUNAS)")
            boundary_mid = master_ids[4]  # baris ke-5 = index 4
            conn.execute(text("""
                UPDATE transaksi.staging_master
                   SET status_invoice = 'LUNAS'
                 WHERE nama_agen = :n AND master_id = :mid
            """), {"n": AGEN_NAME, "mid": boundary_mid})
            b_bd = _count_batches(conn)
            print(f"  Batches: {len(b_bd)}")
            for b in b_bd:
                print(f"    {b['batch_id']} | {b['tanggal_mulai']} s/d "
                      f"{b['tanggal_selesai']}")
            assert len(b_bd) == 2, (
                f"Boundary di baris 5 dengan termin 14 harus pecah jadi "
                f"2 batch (5 + 7), didapat {len(b_bd)}"
            )
            assert b_bd[0]['tanggal_mulai'] == BASE_DATE
            assert b_bd[0]['tanggal_selesai'] == BASE_DATE + timedelta(days=4)
            assert b_bd[1]['tanggal_mulai'] == BASE_DATE + timedelta(days=5)
            assert b_bd[1]['tanggal_selesai'] == BASE_DATE + timedelta(days=11)
            print("  ✓ PASS (boundary LUNAS pecah batch di baris 5)")

            print("\n" + "=" * 60)
            print("SEMUA VERIFIKASI LULUS")
            print("=" * 60)
            return 0
        finally:
            trans.rollback()
            print("\n[ROLLBACK] Fixture dibersihkan (data riil aman).")


if __name__ == "__main__":
    sys.exit(main())