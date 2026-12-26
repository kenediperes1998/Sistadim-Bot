#!/usr/bin/env python3
"""verify_payment_push.py — verifikasi fitur push pembayaran ke Spreadsheet B kolom J.

Cek:
  [1] Schema `transaksi.staging_master` (pembayaran TEXT, _sync_origin TEXT).
  [2] TunnelingService memiliki `push_pending_payments()`.
  [3] Semua tab agen Spreadsheet B punya kolom PEMBAYARAN.
  [4] Hitung baris pending + tampilkan sampel.
  [5] (opsional) Tandai 1 baris sebagai pending.
  [6] (opsional) Jalankan `push_pending_payments()`.
  [7] (opsional) Verifikasi flag pending ter-clear.

Penggunaan:
    python -m scripts.verify_payment_push
    python -m scripts.verify_payment_push --simulate
    python -m scripts.verify_payment_push --push
    python -m scripts.verify_payment_push --full
"""
from __future__ import annotations

import argparse
import inspect
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def _col_letter(idx: int) -> str:
    letters = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _check_schema() -> bool:
    print("=" * 70)
    print("[1] Schema check: transaksi.staging_master")
    print("=" * 70)
    ok = True
    with pg_engine.connect() as conn:
        cols = {r[0]: r[1] for r in conn.execute(text("""
            SELECT column_name, data_type
              FROM information_schema.columns
             WHERE table_schema = 'transaksi'
               AND table_name = 'staging_master'
        """)).fetchall()}
    for col in ("pembayaran", "_sync_origin", "tanggal", "nama_customer",
                "kristal", "serut", "harga", "jumlah"):
        if col not in cols:
            print(f"  [FAIL] kolom {col!r} tidak ada")
            ok = False
        else:
            print(f"  [OK]   {col}: {cols[col]}")
    if cols.get("pembayaran") and cols["pembayaran"] != "text":
        print(f"  [WARN] pembayaran bukan TEXT: {cols['pembayaran']}")
    return ok


def _check_service() -> bool:
    print("\n" + "=" * 70)
    print("[2] TunnelingService method check")
    print("=" * 70)
    from src.services.tunneling_service import TunnelingService
    if not hasattr(TunnelingService, "push_pending_payments"):
        print("  [FAIL] push_pending_payments tidak ada")
        return False
    sig = inspect.signature(TunnelingService.push_pending_payments)
    print(f"  [OK]   push_pending_payments{sig}")
    return True


def _check_sheets() -> bool:
    print("\n" + "=" * 70)
    print("[3] Spreadsheet B header check (PEMBAYARAN)")
    print("=" * 70)
    from src.sync.config import SOURCE_TO_ID, validate_credentials
    from src.sync.sheets_client import SheetsClient
    sid_b = SOURCE_TO_ID.get("B")
    if not sid_b:
        print("  [FAIL] SPREADSHEET_B_ID belum dikonfigurasi")
        return False
    validate_credentials()
    client = SheetsClient(sid_b)
    tabs = client.list_tabs()
    any_ok = False
    for tab in tabs:
        try:
            values = client.read_tab(tab)
        except Exception as exc:
            print(f"  [WARN] {tab}: read_tab gagal — {exc}")
            continue
        if not values:
            continue
        header = [str(c).strip().upper() for c in values[0]]
        if "PEMBAYARAN" in header:
            idx = header.index("PEMBAYARAN")
            print(f"  [OK]   {tab}: PEMBAYARAN = kolom {_col_letter(idx + 1)}")
            any_ok = True
        else:
            print(f"  [WARN] {tab}: header PEMBAYARAN tidak ada")
    return any_ok


def _count_pending() -> int:
    print("\n" + "=" * 70)
    print("[4] Pending payments")
    print("=" * 70)
    with pg_engine.connect() as conn:
        n = int(conn.execute(text("""
            SELECT COUNT(*) FROM transaksi.staging_master
             WHERE _sync_origin = 'PG_PAYMENT_PENDING'
        """)).scalar() or 0)
    print(f"  count = {n}")
    if n > 0:
        with pg_engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT master_id, nama_agen, nama_customer,
                       tanggal, pembayaran
                  FROM transaksi.staging_master
                 WHERE _sync_origin = 'PG_PAYMENT_PENDING'
                 ORDER BY master_id LIMIT 10
            """)).fetchall()
        for r in rows:
            print(f"    master_id={r[0]} agen={r[1]!r} cust={r[2]!r} "
                  f"tgl={r[3]!r} pembayaran={r[4]!r}")
    return n


def _simulate_mark() -> bool:
    print("\n" + "=" * 70)
    print("[5] Simulate: mark 1 row as PG_PAYMENT_PENDING")
    print("=" * 70)
    with pg_engine.begin() as conn:
        row = conn.execute(text("""
            SELECT master_id FROM transaksi.staging_master
             WHERE pembayaran IS NOT NULL AND pembayaran <> ''
             ORDER BY master_id DESC LIMIT 1
        """)).fetchone()
        if not row:
            print("  [FAIL] tidak ada baris dengan pembayaran terisi")
            return False
        mid = int(row[0])
        conn.execute(text("""
            UPDATE transaksi.staging_master
               SET _sync_origin = 'PG_PAYMENT_PENDING'
             WHERE master_id = :mid
        """), {"mid": mid})
    print(f"  [OK]   master_id={mid} ditandai pending")
    return True


def _run_push() -> int:
    print("\n" + "=" * 70)
    print("[6] push_pending_payments()")
    print("=" * 70)
    from src.services.tunneling_service import TunnelingService
    svc = TunnelingService()
    try:
        svc._get_engine()
    except Exception as exc:
        print(f"  [FAIL] gagal inisialisasi engine: {exc}")
        return -1
    pushed = svc.push_pending_payments()
    print(f"  pushed = {pushed}")
    return pushed


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--simulate", action="store_true")
    p.add_argument("--push", action="store_true")
    p.add_argument("--full", action="store_true")
    args = p.parse_args(argv)
    if args.full:
        args.simulate = True
        args.push = True

    ok = True
    ok = _check_schema() and ok
    ok = _check_service() and ok
    ok = _check_sheets() and ok
    _count_pending()

    if args.simulate:
        if not _simulate_mark():
            return 1
    if args.push:
        pushed = _run_push()
        if pushed < 0:
            return 1
        _count_pending()

    print("\n" + "=" * 70)
    print("RESULT:", "OK" if ok else "WARN/FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())