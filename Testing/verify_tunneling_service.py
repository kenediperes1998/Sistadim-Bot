# scripts/verify_tunneling_service.py
"""Verifikasi TunnelingService — Python-based, TANPA SQL.

Cek:
  1. Konfigurasi SPREADSHEET_B_ID & kredensial Google.
  2. Instance TunnelingService dapat dibuat.
  3. pull_once() berjalan & mengembalikan status SUCCESS.
  4. transaksi.staging_master berisi baris.
  5. 4 tabel turunan (termin, agen, customer, batch) terisi.
  6. transaksi.v_ledger_b mengembalikan data.
  7. Lifecycle start()/stop() mengelola thread.
  8. status() mengembalikan dict dengan field wajib.

Semua query PostgreSQL dieksekusi lewat SQLAlchemy ORM engine
(`pg_engine`) — bukan SQL string di shell.

Exit code 0 = LULUS, non-zero = ada kegagalan.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402

from src.database.connection import pg_engine  # noqa: E402
from src.services.tunneling_service import TunnelingService  # noqa: E402
from src.sync.config import GOOGLE_CREDENTIALS, SOURCE_TO_ID  # noqa: E402


def _check(name: str, ok: bool, detail: str = "") -> int:
    mark = "PASS" if ok else "FAIL"
    line = f"[{mark}] {name}"
    if detail:
        line += f" — {detail}"
    print(line)
    return 0 if ok else 1


def _count(table: str) -> int:
    with pg_engine.connect() as conn:
        value = conn.execute(text(f"SELECT count(*) FROM {table}")).scalar()
    return int(value or 0)


def main() -> int:
    failures = 0

    # ------------------------------------------------------------------
    # 1. Konfigurasi
    # ------------------------------------------------------------------
    b_id = SOURCE_TO_ID.get("B", "")
    failures += _check(
        "SPREADSHEET_B_ID terkonfigurasi",
        bool(b_id),
        detail=f"id={b_id[:20]}…" if b_id else "kosong — set env SPREADSHEET_B_ID",
    )

    failures += _check(
        "Kredensial Google tersedia",
        GOOGLE_CREDENTIALS.is_file(),
        detail=str(GOOGLE_CREDENTIALS),
    )

    if failures:
        print(f"\n[RESULT] {failures} kegagalan konfigurasi — perbaiki dulu.")
        return 1

    # ------------------------------------------------------------------
    # 2. Instance
    # ------------------------------------------------------------------
    svc = TunnelingService(interval_seconds=999999)
    failures += _check(
        "TunnelingService() dibuat",
        isinstance(svc, TunnelingService),
    )

    # ------------------------------------------------------------------
    # 3. pull_once
    # ------------------------------------------------------------------
    result = svc.pull_once()
    print(f"       pull_once() → {json.dumps(result, default=str)[:300]}")
    failures += _check(
        "pull_once() status SUCCESS",
        result.get("status") == "SUCCESS",
        detail=f"changed={result.get('changed')}",
    )

    # ------------------------------------------------------------------
    # 4. staging_master berisi
    # ------------------------------------------------------------------
    try:
        n = _count("transaksi.staging_master")
        failures += _check(
            "transaksi.staging_master berisi",
            n > 0, detail=f"count={n}",
        )
    except Exception as exc:
        failures += 1
        print(f"[FAIL] staging_master query error: {exc}")

    # ------------------------------------------------------------------
    # 5. 4 tabel turunan
    # ------------------------------------------------------------------
    for tbl in ("termin", "agen", "customer", "batch"):
        try:
            n = _count(f"transaksi.{tbl}")
            failures += _check(
                f"transaksi.{tbl} terisi",
                n > 0, detail=f"count={n}",
            )
        except Exception as exc:
            failures += 1
            print(f"[FAIL] transaksi.{tbl} query error: {exc}")

    # ------------------------------------------------------------------
    # 6. v_ledger_b
    # ------------------------------------------------------------------
    try:
        n = _count("transaksi.v_ledger_b")
        failures += _check(
            "transaksi.v_ledger_b berisi",
            n > 0, detail=f"count={n}",
        )
    except Exception as exc:
        failures += 1
        print(f"[FAIL] v_ledger_b query error: {exc}")

    # ------------------------------------------------------------------
    # 7. Lifecycle
    # ------------------------------------------------------------------
    svc2 = TunnelingService(interval_seconds=999999, startup_delay_seconds=0)
    started = svc2.start()
    failures += _check("start() return True", started is True)
    st_live = svc2.status()
    failures += _check(
        "status().thread_alive True setelah start",
        st_live.get("thread_alive") is True,
    )
    svc2.stop()
    st_dead = svc2.status()
    failures += _check(
        "status().thread_alive False setelah stop",
        st_dead.get("thread_alive") is False,
    )

    # ------------------------------------------------------------------
    # 8. Field status lengkap
    # ------------------------------------------------------------------
    required = {
        "enabled", "interval_seconds", "startup_delay_seconds",
        "thread_alive", "last_run_at", "last_result", "last_error",
        "total_runs", "total_failed",
    }
    missing = required - set(st_dead.keys())
    failures += _check(
        "status() field lengkap",
        not missing,
        detail=f"missing={sorted(missing)}" if missing else "",
    )

    # ------------------------------------------------------------------
    # Ringkasan
    # ------------------------------------------------------------------
    print()
    if failures:
        print(f"[RESULT] {failures} kegagalan.")
        return 1
    print("[RESULT] Semua verifikasi LULUS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())