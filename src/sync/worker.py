# /home/nitesane98/Documents/Sistadim-ERP/src/sync/worker.py
"""Worker sync: pull per source (A/B/C) + push via outbox."""
from __future__ import annotations

import logging
import signal
import time
from threading import Event

from .config import (
    PROCESSED_KEYS_RETENTION_DAYS,
    PULL_INTERVAL_SECONDS,
    PUSH_INTERVAL_SECONDS,
    SYNC_PULL_ENABLED,
    SYNC_PUSH_ENABLED,
    WORKER_POLL_SECONDS,
)
from .idempotency import IdempotencyStore
from .outbox import OutboxRepository
from .push_engine import PushEngine
from .sheets_client import SheetsClient
from .upsert_engine import UpsertEngine

log = logging.getLogger(__name__)

_STALE_INFLIGHT_SECONDS = 300
_HOUSEKEEPING_SECONDS = 3600


class SyncWorker:
    def __init__(self, engine,
                 sheets_by_source: dict[str, SheetsClient]):
        self.engine = engine
        self.sheets = sheets_by_source
        self.outbox = OutboxRepository(engine)
        self.idempotency = IdempotencyStore(engine)
        self.push = PushEngine(
            engine, sheets_by_source, self.outbox, self.idempotency,
        )
        # Satu instance UpsertEngine dipakai untuk seluruh tick.
        self.upsert = UpsertEngine(
            engine, sheets_by_source, self.idempotency, self.outbox,
        )
        self._stop = Event()
        self._last_pull = 0.0
        self._last_push = 0.0
        self._last_housekeeping = 0.0

    def stop(self) -> None:
        self._stop.set()

    def run_forever(self) -> None:
        signal.signal(signal.SIGTERM, lambda *_: self.stop())
        signal.signal(signal.SIGINT, lambda *_: self.stop())
        log.info("SyncWorker started.")
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as exc:  # noqa: BLE001
                log.exception("Worker tick error: %s", exc)
            self._stop.wait(WORKER_POLL_SECONDS)
        log.info("SyncWorker stopped.")

    # ------------------------------------------------------------
    def _tick(self) -> None:
        now = time.monotonic()

        if SYNC_PULL_ENABLED and (now - self._last_pull) >= PULL_INTERVAL_SECONDS:
            self._do_pull()
            self._last_pull = now

        if SYNC_PUSH_ENABLED and (now - self._last_push) >= PUSH_INTERVAL_SECONDS:
            self._do_push()
            self._last_push = now

        if (now - self._last_housekeeping) >= _HOUSEKEEPING_SECONDS:
            self._housekeeping()
            self._last_housekeeping = now

    def _do_pull(self) -> None:
        """Pull semua source A/B/C melalui UpsertEngine.

        Perubahan: sebelumnya memanggil parsers.py (pull_source_a/b/c)
        yang tidak tersedia. Sekarang memakai UpsertEngine.pull_source()
        yang menangani transform A/B/C secara internal.
        """
        for source in ("A", "B", "C"):
            if source not in self.sheets:
                continue
            try:
                changed = self.upsert.pull_source(source)
                log.info("PULL %s selesai: %d baris berubah.", source, changed)
            except Exception as exc:  # noqa: BLE001
                log.exception("pull_source('%s') gagal: %s", source, exc)

        # Laporkan anomali transform (mis. invoice fallback tanpa kolom I).
        for a in self.upsert.anomalies:
            log.warning("ANOMALI SYNC: %s", a)

    def _do_push(self) -> None:
        try:
            self.outbox.requeue_stale_inflight(_STALE_INFLIGHT_SECONDS)
        except Exception as exc:  # noqa: BLE001
            log.warning("requeue_stale_inflight gagal: %s", exc)
        while not self._stop.is_set():
            drained = self.push.drain()
            if drained == 0:
                break

    def _housekeeping(self) -> None:
        try:
            n1 = self.outbox.purge_done(retention_days=7)
            n2 = self.idempotency.purge(
                retention_days=PROCESSED_KEYS_RETENTION_DAYS)
            log.info("Housekeeping: outbox=%d keys=%d", n1, n2)
        except Exception as exc:  # noqa: BLE001
            log.warning("Housekeeping gagal: %s", exc)


__all__ = ["SyncWorker"]