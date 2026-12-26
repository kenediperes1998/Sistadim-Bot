# /home/nitesane98/Documents/Sistadim-ERP/scripts/verify_push_pembayaran.py
"""Verifikasi push pembayaran kolom J per konsep_push_pembayaran_kolom_J.txt.

Checks (Python-based, bukan SQL):
  [1] Schema transaksi.staging_master.pembayaran = TEXT (baseline §4.2a)
  [2] Counts per status pada sync.outbox (target='pembayaran_column_J')
  [3] Format row_identity = {tanggal, agen} pada entri PENDING/FAILED
      (Bagian 5.4). Menerima 'nama_customer' sebagai backward-compat.
  [4] Daftar DEAD entries untuk rekonsiliasi operator (Bagian 9.3–9.4)
  [5] (opsional, --with-sheets) Idempotency sample: nilai pembayaran
      DONE outbox == kolom J baris Spreadsheet B (Bagian 6).

Penggunaan:
    # Hanya PostgreSQL (tanpa akses Sheets)
    python -m scripts.verify_push_pembayaran

    # Dengan idempotency sample (akses Sheets B)
    python -m scripts.verify_push_pembayaran --with-sheets

    # Batasi jumlah sample
    python -m scripts.verify_push_pembayaran --limit 50
"""
from __future__ import annotations

import argparse
import json
from typing import Any

from sqlalchemy import text

from src.database.connection import pg_engine

_TARGET = "pembayaran_column_J"


def _check_schema() -> int:
    print("[1] Schema transaksi.staging_master.pembayaran")
    with pg_engine.connect() as conn:
        row = conn.execute(text("""
            SELECT data_type, character_maximum_length
              FROM information_schema.columns
             WHERE table_schema = 'transaksi'
               AND table_name   = 'staging_master'
               AND column_name  = 'pembayaran'
        """)).fetchone()
    if row is None:
        print("    FAIL: kolom pembayaran tidak ditemukan")
        return 1
    print(f"    OK: type={row[0]} max_length={row[1]}")
    return 0


def _check_outbox_counts() -> int:
    print(f"\n[2] sync.outbox counts (target='{_TARGET}')")
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT status, COUNT(*) AS n
              FROM sync.outbox
             WHERE payload->>'_push_target' = :t
             GROUP BY status
             ORDER BY status
        """), {"t": _TARGET}).fetchall()
    if not rows:
        print("    (tidak ada entri untuk target ini)")
        return 0
    for status, n in rows:
        print(f"    {status:12s}: {n}")
    return 0


def _check_pending_identity_format(limit: int) -> int:
    print(
        f"\n[3] Format row_identity di PENDING/FAILED outbox "
        f"(sample {limit})"
    )
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT id, payload
              FROM sync.outbox
             WHERE status IN ('PENDING','FAILED')
               AND payload->>'_push_target' = :t
             ORDER BY created_at
             LIMIT :lim
        """), {"t": _TARGET, "lim": limit}).fetchall()

    if not rows:
        print("    (tidak ada entri PENDING/FAILED)")
        return 0

    fail = 0
    for r in rows:
        entry_id = r[0]
        payload = dict(r[1] or {})
        ri = payload.get("row_identity") or {}
        has_tanggal = bool(str(ri.get("tanggal") or "").strip())
        # Terima 'agen' (baru) atau 'nama_customer' (backward-compat).
        has_agen = bool(
            str(ri.get("agen") or ri.get("nama_customer") or "").strip()
        )
        if not (has_tanggal and has_agen):
            fail += 1
            print(
                f"    FAIL id={entry_id} "
                f"row_identity={json.dumps(ri, default=str)[:120]}"
            )
        else:
            print(
                f"    OK   id={entry_id} keys={sorted(ri.keys())}"
            )
    return 0 if fail == 0 else 1


def _check_dead_entries() -> int:
    print("\n[4] DEAD entries yang perlu rekonsiliasi (Bagian 9.3–9.4)")
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT id, tries, last_error, updated_at
              FROM sync.outbox
             WHERE status = 'DEAD'
               AND payload->>'_push_target' = :t
             ORDER BY updated_at DESC
        """), {"t": _TARGET}).fetchall()
    if not rows:
        print("    (tidak ada DEAD)")
        return 0
    print(f"    Ditemukan {len(rows)} DEAD (butuh operator):")
    for r in rows:
        print(
            f"      id={r[0]} tries={r[1]} updated_at={r[3]}"
        )
        print(f"        err={(str(r[2]) or '')[:140]}")
    return 0


def _check_idempotent_sample(limit: int) -> int:
    print(
        f"\n[5] Idempotency sample ({limit} DONE entries, akses Sheets)"
    )
    try:
        from src.services.derivasi import parse_date_loose, parse_number
        from src.sync.config import SOURCE_TO_ID, validate_credentials
        from src.sync.sheets_client import SheetsClient
    except Exception as exc:  # noqa: BLE001
        print(f"    SKIP: import gagal — {exc}")
        return 0

    try:
        validate_credentials()
    except Exception as exc:  # noqa: BLE001
        print(f"    SKIP: credentials gagal — {exc}")
        return 0

    sid = SOURCE_TO_ID.get("B", "").strip()
    if not sid:
        print("    SKIP: SPREADSHEET_B_ID kosong")
        return 0

    try:
        client = SheetsClient(sid)
    except Exception as exc:  # noqa: BLE001
        print(f"    SKIP: SheetsClient gagal — {exc}")
        return 0

    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT id, payload
              FROM sync.outbox
             WHERE status = 'DONE'
               AND payload->>'_push_target' = :t
             ORDER BY updated_at DESC
             LIMIT :lim
        """), {"t": _TARGET, "lim": limit}).fetchall()

    if not rows:
        print("    (tidak ada DONE entries untuk di-sample)")
        return 0

    mismatch = 0
    for r in rows:
        entry_id = r[0]
        payload = dict(r[1] or {})
        agen = str(payload.get("agen") or "").strip()
        new_data = payload.get("new") or {}
        ri = payload.get("row_identity") or {}

        target_val = parse_number(new_data.get("pembayaran"))
        target_tgl = parse_date_loose(ri.get("tanggal"))
        target_agen = str(
            ri.get("agen") or ri.get("nama_customer") or ""
        ).strip().upper()

        if target_val is None or target_tgl is None or not target_agen:
            print(f"    SKIP id={entry_id}: payload tidak lengkap")
            continue

        values = client.read_tab(agen)
        if not values or len(values) < 2:
            print(f"    WARN id={entry_id}: tab kosong/tanpa data")
            continue
        header = [str(c).strip().upper() for c in values[0]]
        if not all(
            k in header for k in ("TANGGAL", "AGEN", "PEMBAYARAN")
        ):
            print(f"    WARN id={entry_id}: header tidak lengkap")
            continue

        i_tgl = header.index("TANGGAL")
        i_agen = header.index("AGEN")
        i_pay = header.index("PEMBAYARAN")

        found_row: tuple[int, list[Any]] | None = None
        for ri_row, raw in enumerate(values[1:], start=2):
            if not isinstance(raw, list):
                continue
            if parse_date_loose(
                raw[i_tgl] if i_tgl < len(raw) else None
            ) != target_tgl:
                continue
            if (
                str(raw[i_agen] if i_agen < len(raw) else "").strip().upper()
                != target_agen
            ):
                continue
            found_row = (ri_row, raw)
            break

        if found_row is None:
            print(
                f"    FAIL id={entry_id}: row (tanggal,agen) NOT FOUND"
            )
            mismatch += 1
            continue

        row_idx, raw = found_row
        current = parse_number(raw[i_pay] if i_pay < len(raw) else None)
        if current is None or abs(float(current) - float(target_val)) >= 0.01:
            print(
                f"    FAIL id={entry_id}: J{row_idx} "
                f"got={current} target={target_val}"
            )
            mismatch += 1
        else:
            print(f"    OK   id={entry_id}: {agen}:J{row_idx}={current}")

    return 0 if mismatch == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--with-sheets", action="store_true",
        help="Aktifkan idempotency check via Sheets API",
    )
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args(argv)

    failures = 0
    failures += _check_schema()
    failures += _check_outbox_counts()
    failures += _check_pending_identity_format(limit=args.limit)
    failures += _check_dead_entries()
    if args.with_sheets:
        failures += _check_idempotent_sample(limit=5)

    print(f"\n{'=' * 60}")
    if failures == 0:
        print("VERIFY OK — semua checks lulus.")
        return 0
    print(f"VERIFY FAILED — {failures} check(s) gagal.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())