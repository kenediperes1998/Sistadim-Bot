# /home/nitesane98/Documents/Sistadim-ERP/scripts/db/sync_worker.py
"""Entry point worker sinkronisasi.

Penggunaan:
    python scripts/db/sync_worker.py            # foreground
    python scripts/db/sync_worker.py --once     # satu kali tick
    python scripts/db/sync_worker.py --snapshot # cetak metrics
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from src.sync.config import SOURCE_TO_ID, validate_credentials
from src.sync.monitoring import SyncMonitor
from src.sync.sheets_client import SheetsClient
from src.sync.worker import SyncWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("sync_worker")


def _build_worker() -> SyncWorker:
    from src.database.connection import pg_engine
    validate_credentials()
    clients = {
        src: SheetsClient(sid)
        for src, sid in SOURCE_TO_ID.items() if sid
    }
    return SyncWorker(pg_engine, clients)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync worker PG ⇄ Sheets")
    parser.add_argument("--once", action="store_true",
                        help="Jalankan satu tick lalu keluar.")
    parser.add_argument("--snapshot", action="store_true",
                        help="Cetak metrics lalu keluar.")
    parser.add_argument("--conflicts", type=int, default=0,
                        help="Cetak N konflik terbaru lalu keluar.")
    args = parser.parse_args(argv)

    worker = _build_worker()

    if args.snapshot:
        monitor = SyncMonitor(worker.engine)
        print(json.dumps(monitor.snapshot(), indent=2, default=str))
        return 0

    if args.conflicts > 0:
        monitor = SyncMonitor(worker.engine)
        print(json.dumps(monitor.recent_conflicts(args.conflicts),
                         indent=2, default=str))
        return 0

    if args.once:
        worker._tick()
        return 0

    worker.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())