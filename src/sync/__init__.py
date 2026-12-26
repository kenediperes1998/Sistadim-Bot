# /home/nitesane98/Documents/Sistadim-ERP/src/sync/__init__.py
"""Sync engine: PostgreSQL (primary) ⇄ Google Sheets (mirror).

Peta alur:
  A — 1 sheet = 1 tabel (security.*).
  B — N sheet agen → 6 tabel transaksi (transform di transforms.spreadsheet_b).
  C — N sheet shift → 4 tabel operasional (transform di transforms.spreadsheet_c).
"""
from __future__ import annotations

from .config import (
    PG_DSN,
    GOOGLE_CREDENTIALS,
    GOOGLE_SHEETS_SCOPES,
    SHEETS_WRITE_TIMEOUT,
    SOURCE_TO_ID,
    WORKER_POLL_SECONDS,
    WORKER_BATCH_SIZE,
    WORKER_MAX_TRIES,
    WORKER_BACKOFF_BASE,
    WORKER_BACKOFF_MAX,
    SYNC_PULL_ENABLED,
    SYNC_PUSH_ENABLED,
    PULL_INTERVAL_SECONDS,
    PUSH_INTERVAL_SECONDS,
    PROCESSED_KEYS_RETENTION_DAYS,
    SYNC_COL_HASH,
    SYNC_COL_UPDATED,
    SYNC_COL_ORIGIN,
    SYNC_PG_AUTHORITATIVE,
    SYNC_PUSH_CHUNK,
    resolve_spreadsheet_id,
    validate_credentials,
)
from .mapping import (
    TableMapping,
    MAPPINGS,
    BY_SHEET,
    BY_TABLE,
    B_SOURCE,
    B_TARGETS,
    C_SOURCE,
    C_TARGETS,
    SHEET_TO_TABLE,
    COLUMNS,
    columns_for,
    quoted_columns,
    table_info,
    mapping_for_sheet,
    mapping_for_table,
)
from .sheets_client import SheetsClient
from .outbox import OutboxRepository, OutboxRow
from .idempotency import IdempotencyStore
from .conflict import LastWriteWins, ConflictDecision
from .upsert_engine import UpsertEngine
from .push_engine import PushEngine
from .drive_watch import DriveWatcher
from .monitoring import SyncMonitor
from .worker import SyncWorker
from .scheduler import start_sync_scheduler, stop_sync_scheduler

from . import transforms  # noqa: F401

__all__ = [
    # config
    "PG_DSN", "GOOGLE_CREDENTIALS", "GOOGLE_SHEETS_SCOPES",
    "SHEETS_WRITE_TIMEOUT",
    "SOURCE_TO_ID", "resolve_spreadsheet_id", "validate_credentials",
    "WORKER_POLL_SECONDS", "WORKER_BATCH_SIZE", "WORKER_MAX_TRIES",
    "WORKER_BACKOFF_BASE", "WORKER_BACKOFF_MAX",
    "SYNC_PULL_ENABLED", "SYNC_PUSH_ENABLED",
    "PULL_INTERVAL_SECONDS", "PUSH_INTERVAL_SECONDS",
    "PROCESSED_KEYS_RETENTION_DAYS",
    "SYNC_COL_HASH", "SYNC_COL_UPDATED", "SYNC_COL_ORIGIN",
    "SYNC_PG_AUTHORITATIVE", "SYNC_PUSH_CHUNK",
    # mapping
    "TableMapping", "MAPPINGS", "BY_SHEET", "BY_TABLE",
    "B_SOURCE", "B_TARGETS", "C_SOURCE", "C_TARGETS",
    "SHEET_TO_TABLE", "COLUMNS",
    "columns_for", "quoted_columns", "table_info",
    "mapping_for_sheet", "mapping_for_table",
    # engine
    "SheetsClient",
    "OutboxRepository", "OutboxRow",
    "IdempotencyStore",
    "LastWriteWins", "ConflictDecision",
    "UpsertEngine", "PushEngine",
    "DriveWatcher", "SyncMonitor",
    "SyncWorker",
    "start_sync_scheduler", "stop_sync_scheduler",
    "transforms",
]