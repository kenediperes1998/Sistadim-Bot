# /home/nitesane98/Documents/Sistadim-ERP/src/sync/monitoring.py
"""Monitoring metrics sinkronisasi."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

log = logging.getLogger(__name__)


class SyncMonitor:
    def __init__(self, engine: Engine):
        self.engine = engine

    def snapshot(self) -> dict[str, Any]:
        with self.engine.connect() as conn:
            row = conn.execute(text("SELECT * FROM sync.metrics")).fetchone()
        return dict(row._mapping) if row else {}

    def recent_conflicts(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT * FROM sync.conflict_log "
                    "ORDER BY decided_at DESC LIMIT :lim"
                ),
                {"lim": int(limit)},
            ).fetchall()
        return [dict(r._mapping) for r in rows]

    def sheet_states(self) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                text("SELECT * FROM sync.sheet_state ORDER BY source, sheet_name")
            ).fetchall()
        return [dict(r._mapping) for r in rows]


__all__ = ["SyncMonitor"]