# /home/nitesane98/Documents/Sistadim-ERP/src/sync/idempotency.py
"""Idempotency & dedup berbasis sync.processed_keys."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine


def _hash_key(key: dict[str, Any]) -> str:
    payload = json.dumps(key, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class IdempotencyStore:
    def __init__(self, engine: Engine):
        self.engine = engine

    def seen(self, key: dict[str, Any], direction: str,
             revision: str) -> bool:
        with self.engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT 1 FROM sync.processed_keys "
                    "WHERE key_hash=:k AND direction=:d AND revision=:r LIMIT 1"
                ),
                {"k": _hash_key(key), "d": direction, "r": revision},
            ).fetchone()
        return row is not None

    def mark(self, key: dict[str, Any], direction: str,
             revision: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sync.processed_keys"
                    "(key_hash, direction, revision) "
                    "VALUES (:k, :d, :r) "
                    "ON CONFLICT (key_hash, direction, revision) DO NOTHING"
                ),
                {"k": _hash_key(key), "d": direction, "r": revision},
            )

    def purge(self, retention_days: int) -> int:
        with self.engine.begin() as conn:
            res = conn.execute(
                text(
                    "DELETE FROM sync.processed_keys "
                    "WHERE processed_at < now() - make_interval(days => :d)"
                ),
                {"d": int(retention_days)},
            )
        return int(res.rowcount or 0)


__all__ = ["IdempotencyStore"]