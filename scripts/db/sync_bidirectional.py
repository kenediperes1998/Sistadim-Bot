# /home/nitesane98/Documents/Sistadim-ERP/scripts/db/sync_bidirectional.py
"""Entrypoint CLI sinkronisasi Google Sheets ⇄ PostgreSQL.

Penggunaan (dari root project):
    python -m scripts.db.sync_bidirectional --pull-only
    python -m scripts.db.sync_bidirectional --push-only
    python -m scripts.db.sync_bidirectional --full
    python -m scripts.db.sync_bidirectional --tab dB_users
    python -m scripts.db.sync_bidirectional --list-tabs
    python -c "from scripts.db.sync_bidirectional import _build_clients, _build_upsert_engine; from src.sync.config import validate_credentials; validate_credentials(); e=_build_upsert_engine(_build_clients()); print('PULL A:', e.pull_source('A')); [print('ANOMALI:', a) for a in e.anomalies]"
    python -c "from scripts.db.sync_bidirectional import _build_clients, _build_upsert_engine; from src.sync.config import validate_credentials; validate_credentials(); e=_build_upsert_engine(_build_clients()); print('PULL B:', e.pull_source('B')); [print('ANOMALI:', a) for a in e.anomalies]"
    python -c "from scripts.db.sync_bidirectional import _build_clients, _build_upsert_engine; from src.sync.config import validate_credentials; validate_credentials(); e=_build_upsert_engine(_build_clients()); print('PULL C:', e.pull_source('C')); [print('ANOMALI:', a) for a in e.anomalies]"

Cakupan:
- PULL A/B/C melalui UpsertEngine.pull_source() yang menangani:
    * A: 1 sheet = 1 tabel (security.*)
    * B: N sheet agen → 6 tabel transaksi
    * C: N sheet shift → 4 tabel operasional
- PUSH hanya untuk source A (tabel dengan read_only=FALSE).
  B/C tidak dipush karena semua read_only=TRUE (anti-loop).

Catatan: script ini dapat dijalankan sebagai module (`-m`) supaya
package `src` di root project dapat diimpor tanpa perlu PYTHONPATH.
"""
from __future__ import annotations

import argparse
import logging
import sys

from src.database.connection import pg_engine
from src.sync.config import SOURCE_TO_ID, validate_credentials
from src.sync.idempotency import IdempotencyStore
from src.sync.mapping import MAPPINGS, B_TARGETS, C_TARGETS
from src.sync.outbox import OutboxRepository
from src.sync.sheets_client import SheetsClient
from src.sync.sync_service import SyncService
from src.sync.upsert_engine import UpsertEngine


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("sync_bidirectional")

# Himpunan sheet source A (1:1 sheet → tabel).
_A_TABS: frozenset[str] = frozenset(m.sheet for m in MAPPINGS)


# ============================================================
# HELPERS
# ============================================================
def _build_clients() -> dict[str, SheetsClient]:
    """Bangun SheetsClient per source yang terkonfigurasi."""
    return {
        src: SheetsClient(sid)
        for src, sid in SOURCE_TO_ID.items() if sid
    }


def _build_upsert_engine(clients: dict[str, SheetsClient]) -> UpsertEngine:
    """Bangun UpsertEngine dengan dependencies standar."""
    return UpsertEngine(
        pg_engine,
        clients,
        IdempotencyStore(pg_engine),
        OutboxRepository(pg_engine),
    )


# ============================================================
# ARGPARSE
# ============================================================
def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Sinkronisasi Sheets ⇄ PostgreSQL (source A/B/C)"
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument(
        "--pull-only", action="store_true",
        help="Sheets → PostgreSQL untuk A, B, C.",
    )
    g.add_argument(
        "--push-only", action="store_true",
        help="PostgreSQL → Sheets untuk tabel A (non-read-only).",
    )
    g.add_argument(
        "--full", action="store_true",
        help="Pull A/B/C lalu push tabel A.",
    )
    g.add_argument(
        "--tab", metavar="NAMA",
        help="Sync satu tab source A (pull + push).",
    )
    p.add_argument(
        "--list-tabs", action="store_true",
        help="Tampilkan peta tab source A dan target B/C lalu keluar.",
    )
    return p.parse_args(argv)


# ============================================================
# COMMANDS
# ============================================================
def _cmd_list_tabs() -> int:
    print("=== Source A: 1 sheet = 1 tabel ===")
    for m in MAPPINGS:
        flag = "READ-ONLY" if m.read_only else "RW"
        print(
            f"  {m.sheet:22s} → {m.schema}.{m.table:18s} "
            f"(source={m.source}, {flag})"
        )

    print()
    print("=== Source B: N sheet agen → 6 tabel transaksi ===")
    for name, info in B_TARGETS.items():
        flag = "READ-ONLY" if info["read_only"] else "RW"
        print(
            f"  <agen> → {info['schema']}.{info['table']:14s} "
            f"(key={','.join(info['logical_key'])}, {flag})"
        )

    print()
    print("=== Source C: N sheet shift → 4 tabel operasional ===")
    for name, info in C_TARGETS.items():
        flag = "READ-ONLY" if info["read_only"] else "RW"
        print(
            f"  <DD S#> → {info['schema']}.{info['table']:14s} "
            f"(key={','.join(info['logical_key'])}, {flag})"
        )
    return 0


def _cmd_pull(clients: dict[str, SheetsClient]) -> int:
    """Pull A/B/C via UpsertEngine.pull_source()."""
    engine = _build_upsert_engine(clients)
    total = 0
    for src in ("A", "B", "C"):
        if src not in clients:
            log.info("Source %s tidak dikonfigurasi, skip.", src)
            continue
        try:
            changed = engine.pull_source(src)
            log.info("PULL %s selesai — %d baris berubah.", src, changed)
            total += changed
        except Exception as exc:  # noqa: BLE001
            log.exception("pull_source('%s') gagal: %s", src, exc)
    for a in engine.anomalies:
        log.warning("ANOMALI SYNC: %s", a)
    log.info("Pull selesai — total %d baris berubah/ditulis.", total)
    return 0


def _cmd_push(clients: dict[str, SheetsClient]) -> int:
    """Push tabel A yang read_only=FALSE ke Sheets."""
    svc = SyncService(pg_engine, sheets_by_source=clients)
    total = 0
    for m in MAPPINGS:
        if m.read_only:
            continue
        try:
            pushed = svc.push(m.sheet)
            log.info("PUSH %s — %d baris.", m.sheet, pushed)
            total += pushed
        except Exception as exc:  # noqa: BLE001
            log.exception("push('%s') gagal: %s", m.sheet, exc)
    log.info("Push selesai — total %d baris ditulis ke Sheets.", total)
    return 0


def _cmd_tab(clients: dict[str, SheetsClient], tab: str) -> int:
    """Sync satu tab source A (pull + push). Tab B/C tidak didukung di sini."""
    if tab not in _A_TABS:
        log.error(
            "Tab '%s' bukan source A. Untuk B/C gunakan --pull-only "
            "(transform per agen/shift).", tab,
        )
        return 2
    svc = SyncService(pg_engine, sheets_by_source=clients)
    info = svc.sync_tab(tab)
    log.info("%s → %s", tab, info)
    return 0


# ============================================================
# MAIN
# ============================================================
def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])

    if args.list_tabs:
        return _cmd_list_tabs()

    validate_credentials()
    clients = _build_clients()
    if not clients:
        log.error("Tidak ada SOURCE_TO_ID yang dikonfigurasi.")
        return 2

    if args.pull_only:
        return _cmd_pull(clients)
    if args.push_only:
        return _cmd_push(clients)
    if args.full:
        rc = _cmd_pull(clients)
        if rc != 0:
            return rc
        return _cmd_push(clients)
    if args.tab:
        return _cmd_tab(clients, args.tab)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())