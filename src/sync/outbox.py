# /home/nitesane98/Documents/Sistadim-ERP/src/sync/outbox.py
"""Repository untuk sync.outbox."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine


@dataclass(frozen=True)
class OutboxRow:
    id: int
    schema_name: str
    table_name: str
    op: str
    key: dict[str, Any]
    payload: dict[str, Any]
    origin: str
    tries: int


class OutboxRepository:
    def __init__(self, engine: Engine):
        self.engine = engine

    # ------------------------------------------------------------------
    # Enqueue (dipakai manual bila perlu; normalnya via trigger)
    # ------------------------------------------------------------------
    def enqueue(
        self,
        schema_name: str,
        table_name: str,
        op: str,
        key: dict[str, Any],
        payload: dict[str, Any],
        origin: str = "PG",
    ) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sync.outbox"
                    "(schema_name, table_name, op, key_json, payload, origin) "
                    "VALUES (:s, :t, :o, CAST(:k AS JSONB), CAST(:p AS JSONB), :origin)"
                ),
                {"s": schema_name, "t": table_name, "o": op,
                 "k": json.dumps(key), "p": json.dumps(payload, default=str),
                 "origin": origin},
            )

    # ------------------------------------------------------------------
    # Claim batch untuk di-proses
    # ------------------------------------------------------------------
    def claim_batch(self, size: int, max_tries: int) -> list[OutboxRow]:
        """Ambil batch PENDING/FAILED dan tandai IN_FLIGHT."""
        with self.engine.begin() as conn:
            rows = conn.execute(
                text(
                    """
                    WITH picked AS (
                        SELECT id FROM sync.outbox
                        WHERE status IN ('PENDING','FAILED')
                          AND next_try_at <= now()
                          AND tries < :mt
                        ORDER BY created_at
                        FOR UPDATE SKIP LOCKED
                        LIMIT :lim
                    )
                    UPDATE sync.outbox o
                    SET status = 'IN_FLIGHT',
                        tries = o.tries + 1,
                        updated_at = now()
                    FROM picked
                    WHERE o.id = picked.id
                    RETURNING o.id, o.schema_name, o.table_name, o.op,
                              o.key_json, o.payload, o.origin, o.tries
                    """
                ),
                {"lim": int(size), "mt": int(max_tries)},
            ).fetchall()
        return [
            OutboxRow(
                id=int(r[0]), schema_name=r[1], table_name=r[2],
                op=r[3], key=dict(r[4] or {}), payload=dict(r[5] or {}),
                origin=r[6], tries=int(r[7]),
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # State transitions
    # ------------------------------------------------------------------
    def mark_done(self, row_id: int) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text("UPDATE sync.outbox SET status='DONE', "
                     "updated_at=now() WHERE id=:id"),
                {"id": int(row_id)},
            )

    def mark_failed(self, row_id: int, error: str,
                    next_try_at: datetime, dead: bool = False) -> None:
        status = "DEAD" if dead else "FAILED"
        with self.engine.begin() as conn:
            conn.execute(
                text("UPDATE sync.outbox SET status=:st, last_error=:err, "
                     "next_try_at=:nt, updated_at=now() WHERE id=:id"),
                {"st": status, "err": str(error)[:1000],
                 "nt": next_try_at, "id": int(row_id)},
            )

    def requeue_stale_inflight(self, ttl_seconds: int) -> int:
        """Kembalikan IN_FLIGHT yang sudah terlalu lama ke PENDING."""
        with self.engine.begin() as conn:
            res = conn.execute(
                text(
                    "UPDATE sync.outbox SET status='PENDING', updated_at=now() "
                    "WHERE status='IN_FLIGHT' "
                    "AND updated_at < now() - make_interval(secs => :ttl)"
                ),
                {"ttl": int(ttl_seconds)},
            )
        return int(res.rowcount or 0)

    def purge_done(self, retention_days: int) -> int:
        with self.engine.begin() as conn:
            res = conn.execute(
                text(
                    "DELETE FROM sync.outbox "
                    "WHERE status='DONE' "
                    "AND updated_at < now() - make_interval(days => :d)"
                ),
                {"d": int(retention_days)},
            )
        return int(res.rowcount or 0)

    def has_pending_for_key(self, schema: str, table: str,
                            key: dict[str, Any]) -> bool:
        with self.engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT 1 FROM sync.outbox "
                    "WHERE schema_name=:s AND table_name=:t "
                    "AND key_json = CAST(:k AS JSONB) "
                    "AND status IN ('PENDING','IN_FLIGHT','FAILED') LIMIT 1"
                ),
                {"s": schema, "t": table, "k": json.dumps(key, default=str)},
            ).fetchone()
        return row is not None


__all__ = ["OutboxRepository", "OutboxRow"]