# /home/nitesane98/Documents/Sistadim-ERP/src/sync/push_engine.py
"""PUSH: PostgreSQL → Sheets via outbox."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .config import (
    WORKER_BACKOFF_BASE,
    WORKER_BACKOFF_MAX,
    WORKER_BATCH_SIZE,
    WORKER_MAX_TRIES,
)
from .idempotency import IdempotencyStore
from .mapping import mapping_for_table
from .outbox import OutboxRepository, OutboxRow
from .sheets_client import SheetsClient

log = logging.getLogger(__name__)


class PushEngine:
    def __init__(
        self,
        engine: Engine,
        sheets_by_source: dict[str, SheetsClient],
        outbox: OutboxRepository,
        idempotency: IdempotencyStore,
    ):
        self.engine = engine
        self.sheets = sheets_by_source
        self.outbox = outbox
        self.idempotency = idempotency

    # ------------------------------------------------------------------
    def drain(self) -> int:
        rows = self.outbox.claim_batch(WORKER_BATCH_SIZE, WORKER_MAX_TRIES)
        if not rows:
            return 0

        done = 0
        for row in rows:
            try:
                self._apply(row)
                self.outbox.mark_done(row.id)
                done += 1
            except Exception as exc:  # noqa: BLE001
                self._schedule_retry(row, exc)
        log.info("PUSH drained: %d/%d ok.", done, len(rows))
        return done

    # ------------------------------------------------------------------
    def _apply(self, row: OutboxRow) -> None:
        mapping = mapping_for_table(row.schema_name, row.table_name)
        if mapping.read_only:
            # read-only: skip push (tidak menimpa formula/derivasi)
            return
        client = self.sheets.get(mapping.source)
        if client is None:
            raise RuntimeError(f"Client Sheets source {mapping.source} tidak ada.")

        revision = f"{row.op}:{row.id}"
        if self.idempotency.seen(row.key, "PUSH", revision):
            return

        values_row = self._row_values(row)
        col_map = self._header_map(client, mapping.sheet)

        target_row = self._find_row(client, mapping.sheet, col_map, row.key)

        if row.op == "DELETE":
            if target_row > 0:
                client.delete_row(mapping.sheet, target_row)
        elif row.op in ("INSERT", "UPDATE"):
            if target_row > 0:
                client.update_row(
                    mapping.sheet, target_row, "A", values_row,
                )
            else:
                client.append_row(mapping.sheet, values_row)

        self.idempotency.mark(row.key, "PUSH", revision)
        self._record_push_state(mapping.source, mapping.sheet)

    # ------------------------------------------------------------------
    def _row_values(self, row: OutboxRow) -> list[Any]:
        """Susun nilai sesuai urutan kolom header di Sheet.

        Perubahan: sebelumnya urutan mengikuti dict payload sehingga nilai
        bisa tertulis ke kolom yang salah. Sekarang urutan diambil dari
        header Sheet (dengan membuang kolom bantu sync).
        """
        mapping = mapping_for_table(row.schema_name, row.table_name)
        data: dict[str, Any] = (row.payload.get("new")
                                or row.payload.get("old") or {})
        if not data:
            return []

        client = self.sheets.get(mapping.source)
        if client is None:
            raise RuntimeError(
                f"Client Sheets source {mapping.source} tidak ada."
            )

        # Ambil header sheet + urutkan kolom sesuai posisinya.
        col_map = self._header_map(client, mapping.sheet)
        if not col_map:
            raise RuntimeError(
                f"Sheet {mapping.sheet} tidak memiliki header."
            )

        skip_cols = {
            "_sync_updated_at", "_sync_hash",
            "_sync_origin", "_row_id",
        }
        ordered_cols = sorted(
            (c for c in col_map.keys() if c not in skip_cols),
            key=lambda c: col_map[c],
        )
        return [_to_cell(data.get(c)) for c in ordered_cols]

    def _header_map(self, client: SheetsClient,
                    sheet: str) -> dict[str, int]:
        values = client.read_tab(sheet)
        if not values:
            return {}
        header = [str(c).strip() for c in values[0]]
        return {name: idx for idx, name in enumerate(header)}

    def _find_row(self, client: SheetsClient, sheet: str,
                  col_map: dict[str, int], key: dict[str, Any]) -> int:
        """Return nomor baris (1-based) yang cocok dengan key, atau -1."""
        if not col_map:
            return -1
        values = client.read_tab(sheet)
        if len(values) < 2:
            return -1

        # Kolom-kolom key harus ada di header
        key_idx = {k: col_map.get(k) for k in key.keys()}
        if any(v is None for v in key_idx.values()):
            return -1

        for i, raw in enumerate(values[1:], start=2):
            match = True
            for k, idx in key_idx.items():
                cell = str(raw[idx]).strip() if idx < len(raw) else ""
                target = str(key.get(k) or "").strip()
                if cell != target:
                    match = False
                    break
            if match:
                return i
        return -1

    # ------------------------------------------------------------------
    def _schedule_retry(self, row: OutboxRow, exc: Exception) -> None:
        delay = min(
            WORKER_BACKOFF_BASE ** max(row.tries, 1),
            WORKER_BACKOFF_MAX,
        )
        next_try = datetime.now(timezone.utc) + timedelta(seconds=delay)
        dead = row.tries >= WORKER_MAX_TRIES
        self.outbox.mark_failed(row.id, str(exc), next_try, dead=dead)
        log.warning("Outbox %s retry in %.1fs (tries=%d, dead=%s): %s",
                    row.id, delay, row.tries, dead, exc)

    def _record_push_state(self, source: str, sheet: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sync.sheet_state(source, sheet_name, last_push_at) "
                    "VALUES (:s, :sh, now()) "
                    "ON CONFLICT (source, sheet_name) DO UPDATE SET "
                    "last_push_at = EXCLUDED.last_push_at"
                ),
                {"s": source, "sh": sheet},
            )


def _to_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    return value


__all__ = ["PushEngine"]