# /home/nitesane98/Documents/Sistadim-ERP/src/sync/scheduler.py
"""Scheduler APScheduler untuk worker (compatibility)."""
from __future__ import annotations

import logging
import threading

from .config import SYNC_INTERVAL
from .sheets_client import SheetsClient
from .worker import SyncWorker

log = logging.getLogger(__name__)

_worker: SyncWorker | None = None
_thread: threading.Thread | None = None


def start_sync_scheduler(_service=None) -> threading.Thread:
    """Kompatibilitas: mulai SyncWorker di thread daemon."""
    global _worker, _thread
    if _thread and _thread.is_alive():
        return _thread

    from src.database.connection import pg_engine
    from .config import SOURCE_TO_ID, validate_credentials

    validate_credentials()
    clients: dict[str, SheetsClient] = {}
    for src, sid in SOURCE_TO_ID.items():
        if sid:
            clients[src] = SheetsClient(sid)

    _worker = SyncWorker(pg_engine, clients)
    _thread = threading.Thread(
        target=_worker.run_forever,
        name="sync-worker",
        daemon=True,
    )
    _thread.start()
    log.info("SyncWorker thread aktif.")
    return _thread


def stop_sync_scheduler() -> None:
    global _worker, _thread
    if _worker:
        _worker.stop()
    if _thread:
        _thread.join(timeout=10)
    _worker = None
    _thread = None
    log.info("SyncWorker dihentikan.")


__all__ = ["start_sync_scheduler", "stop_sync_scheduler"]