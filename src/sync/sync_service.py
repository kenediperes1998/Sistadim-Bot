# /home/nitesane98/Documents/Sistadim-ERP/src/sync/sync_service.py
"""Sinkronisasi dua arah Google Sheets ⇄ PostgreSQL.

Aturan:
  1. PULL (Sheets → PG) selalu dijalankan dulu.
  2. PUSH (PG → Sheets) hanya untuk tab non-read-only.
  3. Anti-loop: pull SET LOCAL sync.origin = 'SHEETS'.
  4. Idempotent: baris di-upsert berdasarkan logical key.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .config import (
    SYNC_COL_HASH,
    SYNC_COL_UPDATED,
    SYNC_PG_AUTHORITATIVE,
    SYNC_PUSH_CHUNK,
    SYNC_PUSH_ENABLED,
)
from .mapping import (
    B_TARGETS,
    C_TARGETS,
    MAPPINGS,
    columns_for,
    quoted_columns,
    table_info,
)
from .sheets_client import SheetsClient

log = logging.getLogger(__name__)


# ============================================================
# Helper
# ============================================================
def _quote(schema: str, table: str, col: str) -> str:
    if col in quoted_columns(schema, table):
        return f'"{col}"'
    return col


def _row_hash(row: dict[str, Any]) -> str:
    payload = json.dumps(row, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _normalize_header(raw_header: list[Any]) -> list[str]:
    return [
        str(h).strip()
        for h in raw_header
        if str(h).strip() not in (SYNC_COL_UPDATED, SYNC_COL_HASH)
    ]


def _rows_from_values(
    values: list[list[Any]],
) -> tuple[list[str], list[dict[str, Any]]]:
    if not values:
        return [], []
    header = [str(c).strip() for c in values[0]]
    rows: list[dict[str, Any]] = []
    for raw in values[1:]:
        if not raw or all(str(c).strip() == "" for c in raw):
            continue
        row = {header[i]: (raw[i] if i < len(raw) else None)
               for i in range(len(header))}
        rows.append(row)
    return header, rows


# ============================================================
# SyncService
# ============================================================
class SyncService:
    def __init__(
        self,
        engine: Engine,
        sheets_by_source: dict[str, SheetsClient] | None = None,
        sheets: SheetsClient | None = None,
    ) -> None:
        self.engine = engine
        self._sheets_by_source: dict[str, SheetsClient] = dict(
            sheets_by_source or {}
        )
        self._legacy_sheets = sheets

    def _client_for(self, source: str) -> SheetsClient:
        if self._legacy_sheets is not None:
            return self._legacy_sheets
        key = str(source or "S").strip().upper()
        if key not in self._sheets_by_source:
            self._sheets_by_source[key] = SheetsClient.for_source(key)
        return self._sheets_by_source[key]

    # ------------------------------------------------------------------
    # PULL
    # ------------------------------------------------------------------
    def pull(self, tab: str) -> int:
        # A: 1 sheet = 1 tabel
        if tab in {m.sheet for m in MAPPINGS}:
            return self._pull_a(tab)
        log.warning("Tab '%s' tidak dipetakan (pull).", tab)
        return 0

    def _pull_a(self, tab: str) -> int:
        try:
            schema, table, logical_key, source, _read_only = table_info(tab)
        except KeyError:
            log.warning("Tab '%s' tidak dipetakan, dilewati.", tab)
            return 0

        cols = columns_for(schema, table)
        client = self._client_for(source)
        values = client.read_tab(tab)
        if len(values) < 2:
            return 0

        header, sheet_rows = _rows_from_values(values)
        header_clean = _normalize_header(header)
        upper_header = {h.upper(): i for i, h in enumerate(header)}

        missing = [c for c in cols if c.upper() not in upper_header]
        if missing:
            log.warning(
                "Tab '%s' kehilangan kolom %s. PULL dilewati.",
                tab, missing,
            )
            return 0

        changed = 0
        with self.engine.begin() as conn:
            # ANTI-LOOP: pull tidak memicu outbox.
            conn.execute(text("SET LOCAL sync.origin = 'SHEETS'"))

            for raw in values[1:]:
                if not raw or all(str(c).strip() == "" for c in raw):
                    continue

                record: dict[str, Any] = {}
                for c in cols:
                    i = upper_header[c.upper()]
                    record[c] = raw[i] if i < len(raw) else None

                updated_at = _now_iso()
                row_hash = _row_hash(record)
                record[SYNC_COL_UPDATED] = updated_at
                record[SYNC_COL_HASH] = row_hash

                where = " AND ".join(
                    f"{_quote(schema, table, k)} IS NOT DISTINCT FROM :lk_{i}"
                    for i, k in enumerate(logical_key)
                )
                params = {f"lk_{i}": record[k]
                          for i, k in enumerate(logical_key)}

                existing = conn.execute(
                    text(
                        f"SELECT {SYNC_COL_HASH}, {SYNC_COL_UPDATED} "
                        f"FROM {schema}.{table} WHERE {where} LIMIT 1"
                    ),
                    params,
                ).fetchone()

                if existing is not None:
                    existing_hash = existing[0]
                    if existing_hash == row_hash:
                        continue
                    # LWW sederhana: jika PG authoritatif dan updated lebih
                    # baru, skip pull.
                    existing_updated = existing[1]
                    if (
                        existing_updated is not None
                        and str(existing_updated) >= updated_at
                        and SYNC_PG_AUTHORITATIVE
                    ):
                        continue

                insert_cols = cols + [SYNC_COL_UPDATED, SYNC_COL_HASH]
                placeholders = ", ".join(f":{c}" for c in insert_cols)
                quoted_cols = ", ".join(
                    _quote(schema, table, c) for c in insert_cols
                )
                update_set = ", ".join(
                    f"{_quote(schema, table, c)} = "
                    f"EXCLUDED.{_quote(schema, table, c)}"
                    for c in cols
                )
                conflict_cols = ", ".join(
                    _quote(schema, table, k) for k in logical_key
                )

                conn.execute(
                    text(
                        f"INSERT INTO {schema}.{table} ({quoted_cols}) "
                        f"VALUES ({placeholders}) "
                        f"ON CONFLICT ({conflict_cols}) DO UPDATE SET "
                        f"{update_set}, "
                        f"{SYNC_COL_UPDATED} = EXCLUDED.{SYNC_COL_UPDATED}, "
                        f"{SYNC_COL_HASH} = EXCLUDED.{SYNC_COL_HASH}"
                    ),
                    record,
                )
                changed += 1

        log.info("PULL %s → %s.%s: %d baris.", tab, schema, table, changed)
        return changed

    # ------------------------------------------------------------------
    # PUSH (A only; B/C read_only → skip)
    # ------------------------------------------------------------------
    def push(self, tab: str) -> int:
        if not SYNC_PUSH_ENABLED:
            log.info("PUSH dinonaktifkan (SYNC_PUSH_ENABLED=false).")
            return 0

        try:
            schema, table, _logical_key, source, read_only = table_info(tab)
        except KeyError:
            log.warning("Tab '%s' tidak dipetakan (push).", tab)
            return 0

        if read_only:
            log.info("PUSH dilewati untuk tab read-only: %s.", tab)
            return 0

        cols = columns_for(schema, table)
        header = cols + [SYNC_COL_UPDATED, SYNC_COL_HASH]
        select_cols = ", ".join(_quote(schema, table, c) for c in cols)

        with self.engine.connect() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {select_cols}, "
                    f"{SYNC_COL_UPDATED}, {SYNC_COL_HASH} "
                    f"FROM {schema}.{table} "
                    f"ORDER BY 1"
                )
            ).fetchall()

        values: list[list[Any]] = [header]
        for r in rows:
            values.append([_to_cell(v) for v in r])

        client = self._client_for(source)
        client.ensure_header(tab, header)
        client.write_tab(tab, values)
        log.info("PUSH %s.%s → %s: %d baris.", schema, table, tab, len(rows))
        return len(rows)

    def push_in_chunks(self, tab: str) -> int:
        if not SYNC_PUSH_ENABLED:
            return 0
        try:
            schema, table, _lk, source, read_only = table_info(tab)
        except KeyError:
            return 0
        if read_only:
            return 0

        cols = columns_for(schema, table)
        header = cols + [SYNC_COL_UPDATED, SYNC_COL_HASH]
        select_cols = ", ".join(_quote(schema, table, c) for c in cols)

        with self.engine.connect() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {select_cols} "
                    f"FROM {schema}.{table} "
                    f"ORDER BY 1"
                )
            ).fetchall()

        client = self._client_for(source)
        client.ensure_header(tab, header)
        payload = [[_to_cell(v) for v in r] for r in rows]
        total = 0
        for start in range(0, len(payload), SYNC_PUSH_CHUNK):
            chunk = payload[start:start + SYNC_PUSH_CHUNK]
            client.batch_update_rows(tab, chunk, start_row=2 + start)
            total += len(chunk)
        return total

    # ------------------------------------------------------------------
    # Orchestration
    # ------------------------------------------------------------------
    def sync_all(self) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for tab in {m.sheet for m in MAPPINGS}:
            try:
                result[tab] = self.sync_tab(tab)
            except Exception as exc:  # noqa: BLE001
                log.exception("sync_tab('%s') gagal: %s", tab, exc)
                result[tab] = {"error": str(exc)}
        return result

    def sync_tab(self, tab: str) -> dict[str, Any]:
        if tab not in {m.sheet for m in MAPPINGS}:
            return {"error": f"Tab tidak dikenal (A): {tab}"}
        pulled = self.pull(tab)
        pushed = self.push(tab)
        return {"pulled": pulled, "pushed": pushed}

    def pull_only(self, tab: str) -> int:
        return self.pull(tab)

    def push_only(self, tab: str) -> int:
        return self.push(tab)


# ============================================================
# Factory
# ============================================================
def build_sync_service() -> SyncService:
    from src.database.connection import pg_engine  # noqa: WPS433
    from .config import SOURCE_TO_ID, validate_credentials

    validate_credentials()
    clients: dict[str, SheetsClient] = {}
    for src, sid in SOURCE_TO_ID.items():
        if sid:
            clients[src] = SheetsClient(sid)
    return SyncService(pg_engine, sheets_by_source=clients)


__all__ = ["SyncService", "build_sync_service"]