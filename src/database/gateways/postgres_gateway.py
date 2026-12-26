# /home/nitesane98/Documents/Sistadim-ERP/src/database/gateways/postgres_gateway.py
"""PRIMARY gateway: PostgreSQL sebagai implementasi BaseGateway.

Menggantikan GoogleSheetsApiClient untuk seluruh service/repository
yang memanggil `get_database_client()`.

Cakupan:
- Source A: schema `security.*` — 1 worksheet = 1 tabel (dB_users → users).
- Source B: schema `transaksi.*` — worksheet = NAMA TABEL.
- Source C: schema `operasional.*` — worksheet = NAMA TABEL.

[FIX-5-ENTITAS] Source B hanya memuat 5 tabel fisik valid sesuai
`src/services/derivasi.py`:
    staging_master, termin, agen, customer, batch
Tabel downstream lama (penjualan/invoice/pembayaran/komisi/piutang/
pendapatan) sudah di-DROP CASCADE dan TIDAK boleh dirujuk lagi.

Kolom bantu sync `_sync_updated_at` / `_sync_hash` / `_sync_origin`
dan kolom `_row_id` disembunyikan dari konsumen.

[FIX P0-1] Filter dengan key yang tidak ada di kolom exposed sekarang
    di-raise GatewayError, TIDAK di-silent-drop. Ini mencegah scope
    bypass akibat typo filter key.

[FIX P0-2] `_read` menerima parameter `limit` (default 10000) dan
    `offset` opsional. Tanpa limit, query full-table scan dapat
    menghabiskan resource.

[FIX P1-4] `_create` sekarang memakai `RETURNING` untuk mengembalikan
    baris yang baru di-insert (termasuk `_row_id`).

[FIX P1-5] `_update_row` memvalidasi bahwa `_row_id` yang diberikan
    benar-benar ada sebelum UPDATE. Jika tidak ada → GatewayError.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.core.exceptions import GatewayError
from src.database.gateways.base import BaseGateway, UnsupportedOperationError

log = logging.getLogger(__name__)

_A_WORKSHEET_TO_TABLE: dict[str, str] = {
    "dB_users":             "users",
    "dB_role":              "role",
    "dB_permission":        "permission",
    "dB_role_permission":   "role_permission",
    "dB_user_role":         "user_role",
    "dB_user_scope":        "user_scope",
    "dB_request":           "request",
    "dB_output":            "output",
    "dB_chat_log":          "chat_log",
    "dB_audit_log":         "audit_log",
    "dB_setting":           "setting",
    "dB_reference":         "reference",
    "dB_action_matrix":     "action_matrix",
    "dB_api_action":        "api_action",
    "dB_security_model":    "security_model",
    "dB_import_mapping":    "import_mapping",
    "dB_data_dictionary":   "data_dictionary",
    "dB_intent_pattern":    "intent_pattern",
    "dB_constraint":        "constraint",
    "dB_source_registry":   "source_registry",
}

_B_SCHEMA = "transaksi"
_C_SCHEMA = "operasional"

_SYNC_COLS: frozenset[str] = frozenset({
    "_sync_updated_at", "_sync_hash", "_sync_origin",
    "_row_id",
})

_SUPPORTED_OPS: frozenset[str] = frozenset({
    "HEALTH", "LIST_SHEETS", "HEADERS",
    "READ", "READ_MANY", "RAW",
    "CREATE", "UPDATE", "UPDATE_ROW", "DELETE",
})

# [FIX P0-2] Batas default untuk READ tanpa limit eksplisit.
_DEFAULT_READ_LIMIT = 10_000
_MAX_READ_LIMIT = 100_000


def _resolve_table(source: str, worksheet: str) -> tuple[str, str]:
    src = str(source or "A").strip().upper()
    ws = str(worksheet or "").strip()
    if not ws:
        raise GatewayError("worksheet wajib diisi.")

    if src == "A":
        table = _A_WORKSHEET_TO_TABLE.get(ws)
        if not table:
            raise GatewayError(f"Worksheet A tidak dikenal: {ws!r}")
        return "security", table

    if src == "B":
        # [FIX-5-ENTITAS] Hanya 5 tabel fisik valid di schema `transaksi`:
        # staging_master, termin, agen, customer, batch. Tabel downstream
        # lama sudah dihapus (lihat 003_transaksi_tables.sql).
        from src.sync.mapping import B_SOURCE_TABLES
        if ws not in B_SOURCE_TABLES:
            raise GatewayError(
                f"Source B worksheet harus salah satu dari "
                f"{sorted(B_SOURCE_TABLES)}; dapat {ws!r}."
            )
        return _B_SCHEMA, ws

    if src == "C":
        from src.sync.mapping import C_TARGETS
        valid_tables = {info["table"] for info in C_TARGETS.values()}
        if ws not in valid_tables:
            raise GatewayError(
                f"Source C worksheet harus salah satu dari "
                f"{sorted(valid_tables)}; dapat {ws!r}."
            )
        return _C_SCHEMA, ws

    raise GatewayError(f"Source tidak dikenal: {source!r}")


def _ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _validate_filters_against_cols(
    filters: dict[str, Any],
    cols: list[str],
    *,
    table_label: str,
) -> dict[str, Any]:
    """[FIX P0-1] Validasi filter: setiap key HARUS ada di kolom.

    Sebelumnya filter dengan key tidak dikenal di-silent-drop, yang
    dapat menyebabkan scope bypass. Sekarang di-raise GatewayError
    dengan daftar kolom yang valid.
    """
    if not filters:
        return {}
    unknown = [k for k in filters.keys() if k not in cols]
    if unknown:
        raise GatewayError(
            f"Filter key tidak dikenal untuk {table_label}: {unknown}. "
            f"Kolom valid: {sorted(cols)[:30]}{'...' if len(cols) > 30 else ''}"
        )
    return dict(filters)


class PostgresGateway(BaseGateway):
    """Gateway PostgreSQL untuk seluruh service FastAPI."""

    name = "postgres"

    def __init__(self, engine: Engine):
        self._engine = engine

    def supports(self, operation: str) -> bool:
        return str(operation or "").strip().upper() in _SUPPORTED_OPS

    def health(self) -> dict[str, Any]:
        return self.request("HEALTH")

    def get_stats(self) -> dict[str, Any]:
        return {}

    def is_open(self) -> bool:
        return False

    def circuit_state(self) -> str:
        return "closed"

    @property
    def engine(self) -> Engine:
        return self._engine

    def request(
        self,
        operation: str,
        entity: str = "",
        *,
        source: str | None = None,
        spreadsheet_id: str | None = None,
        worksheet: str | None = None,
        request_id: str | None = None,
        is_logging: bool = False,
        **kwargs: Any,
    ) -> Any:
        op = str(operation or "").strip().upper()
        if op not in _SUPPORTED_OPS:
            raise UnsupportedOperationError(
                f"Postgres tidak mendukung operasi {op}."
            )

        ws = worksheet or entity or ""
        src = str(source or "A").strip().upper()

        try:
            if op == "HEALTH":
                return self._health()

            if op == "LIST_SHEETS":
                return self._list_sheets(src)

            schema, table = _resolve_table(src, ws)

            if op == "HEADERS":
                return self._headers(schema, table)
            if op == "READ":
                return self._read(
                    schema, table,
                    kwargs.get("filters"),
                    limit=kwargs.get("limit"),
                    offset=kwargs.get("offset"),
                )
            if op == "READ_MANY":
                return self._read_many(
                    src,
                    kwargs.get("worksheets") or [],
                    kwargs.get("filters"),
                )
            if op == "RAW":
                return self._read_raw(schema, table)
            if op == "CREATE":
                return self._create(schema, table, kwargs.get("data") or {})
            if op == "UPDATE":
                return self._update(
                    schema, table,
                    kwargs.get("id_column"),
                    kwargs.get("record_id"),
                    kwargs.get("data") or {},
                )
            if op == "UPDATE_ROW":
                return self._update_row(
                    schema, table,
                    kwargs.get("row_number"),
                    kwargs.get("data") or {},
                )
            if op == "DELETE":
                return self._delete(
                    schema, table,
                    kwargs.get("id_column"),
                    kwargs.get("record_id"),
                )
        except (GatewayError, UnsupportedOperationError):
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception(
                "Postgres op=%s src=%s ws=%s gagal", op, src, ws
            )
            raise GatewayError(
                f"Postgres {op} gagal: {exc}"
            ) from exc

        raise UnsupportedOperationError(
            f"Postgres tidak mendukung operasi {op}."
        )

    # ------------------------------------------------------------
    # Operations
    # ------------------------------------------------------------
    def _health(self) -> dict[str, Any]:
        with self._engine.connect() as conn:
            row = conn.execute(text("SELECT version()")).fetchone()
        return {
            "status": "ok",
            "version": "postgres",
            "server_version": (str(row[0])[:100] if row else ""),
        }

    def _list_sheets(self, source: str) -> list[str]:
        src = str(source or "A").strip().upper()
        if src == "A":
            return list(_A_WORKSHEET_TO_TABLE.keys())

        if src == "B":
            # [FIX-5-ENTITAS] Baca daftar tabel fisik dari schema `transaksi`
            # dan filter hanya yang termasuk 5 entitas valid.
            from src.sync.mapping import B_SOURCE_TABLES
            schema = _B_SCHEMA
            with self._engine.connect() as conn:
                rows = conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = :s ORDER BY table_name"
                    ),
                    {"s": schema},
                ).fetchall()
            return [
                str(r[0]) for r in rows
                if str(r[0]) in B_SOURCE_TABLES
            ]

        if src == "C":
            schema = _C_SCHEMA
        else:
            return []

        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = :s ORDER BY table_name"
                ),
                {"s": schema},
            ).fetchall()
        return [str(r[0]) for r in rows]

    def _table_exists(self, schema: str, table: str) -> bool:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = :s AND table_name = :t LIMIT 1"
                ),
                {"s": schema, "t": table},
            ).fetchone()
        return row is not None

    def _columns(self, schema: str, table: str) -> list[str]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :s AND table_name = :t "
                    "ORDER BY ordinal_position"
                ),
                {"s": schema, "t": table},
            ).fetchall()
        return [str(r[0]) for r in rows]

    def _exposed_columns(self, schema: str, table: str) -> list[str]:
        cols = self._columns(schema, table)
        return [c for c in cols if c not in _SYNC_COLS]

    def _headers(self, schema: str, table: str) -> list[str]:
        if not self._table_exists(schema, table):
            raise GatewayError(f"Tabel {schema}.{table} tidak ditemukan.")
        return self._exposed_columns(schema, table)

    def _read(
        self,
        schema: str,
        table: str,
        filters: dict[str, Any] | None,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[dict[str, Any]]:
        if not self._table_exists(schema, table):
            raise GatewayError(f"Tabel {schema}.{table} tidak ditemukan.")

        cols = self._exposed_columns(schema, table)
        if not cols:
            return []

        # [FIX P0-1] Validasi filter terhadap kolom SEBELUM query.
        valid_filters = _validate_filters_against_cols(
            filters or {}, cols,
            table_label=f"{schema}.{table}",
        )

        # [FIX P0-2] Terapkan limit default.
        if limit is None:
            limit = _DEFAULT_READ_LIMIT
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = _DEFAULT_READ_LIMIT
        limit = max(1, min(limit, _MAX_READ_LIMIT))

        try:
            offset = int(offset) if offset is not None else 0
        except (TypeError, ValueError):
            offset = 0
        offset = max(0, offset)

        sql = (
            f"SELECT {', '.join(_ident(c) for c in cols)} "
            f"FROM {_ident(schema)}.{_ident(table)}"
        )
        params: dict[str, Any] = {}
        if valid_filters:
            conds = []
            for i, (k, v) in enumerate(valid_filters.items()):
                pname = f"f{i}"
                conds.append(f"{_ident(k)} = :{pname}")
                params[pname] = v
            if conds:
                sql += " WHERE " + " AND ".join(conds)

        sql += f" LIMIT {limit} OFFSET {offset}"

        with self._engine.connect() as conn:
            rows = conn.execute(text(sql), params).fetchall()
        return [dict(r._mapping) for r in rows]

    def _read_many(
        self,
        source: str,
        worksheets: list[str],
        filters: dict[str, Any] | None,
    ) -> dict[str, Any]:
        rows_by_sheet: dict[str, list[dict[str, Any]]] = {}
        for ws in worksheets:
            try:
                schema, table = _resolve_table(source, str(ws))
                rows_by_sheet[str(ws)] = self._read(schema, table, filters)
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "READ_MANY %s/%s gagal: %s", source, ws, exc
                )
                rows_by_sheet[str(ws)] = []
        return {
            "rows_by_sheet": rows_by_sheet,
            "processed": len(rows_by_sheet),
            "truncated": False,
        }

    def _read_raw(self, schema: str, table: str) -> list[list[Any]]:
        if not self._table_exists(schema, table):
            return []
        cols = self._exposed_columns(schema, table)
        if not cols:
            return []
        sql = (
            f"SELECT {', '.join(_ident(c) for c in cols)} "
            f"FROM {_ident(schema)}.{_ident(table)} "
            f"LIMIT {_DEFAULT_READ_LIMIT}"
        )
        with self._engine.connect() as conn:
            rows = conn.execute(text(sql)).fetchall()
        out: list[list[Any]] = [list(cols)]
        for r in rows:
            out.append(list(r))
        return out

    def _create(
        self,
        schema: str,
        table: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(data, dict) or not data:
            raise GatewayError("data CREATE wajib dict tidak kosong.")
        if not self._table_exists(schema, table):
            raise GatewayError(f"Tabel {schema}.{table} tidak ditemukan.")

        cols = self._columns(schema, table)
        valid = {k: v for k, v in data.items() if k in cols}
        if not valid:
            raise GatewayError(
                f"Tidak ada kolom valid di {schema}.{table}: "
                f"{sorted(data.keys())}"
            )

        col_list = ", ".join(_ident(k) for k in valid)
        placeholders = ", ".join(f":{k}" for k in valid)
        # [FIX P1-4] RETURNING untuk mengembalikan baris baru.
        sql = (
            f"INSERT INTO {_ident(schema)}.{_ident(table)} "
            f"({col_list}) VALUES ({placeholders}) RETURNING *"
        )
        with self._engine.begin() as conn:
            row = conn.execute(text(sql), valid).fetchone()
        result = dict(row._mapping) if row else {}
        # Sembunyikan kolom sync dari hasil.
        return {
            "ok": True,
            "inserted": 1,
            "row": {k: v for k, v in result.items() if k not in _SYNC_COLS},
        }

    def _update(
        self,
        schema: str,
        table: str,
        id_column: str | None,
        record_id: str | None,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        if not id_column or record_id is None:
            raise GatewayError("UPDATE butuh id_column dan record_id.")
        if not self._table_exists(schema, table):
            raise GatewayError(f"Tabel {schema}.{table} tidak ditemukan.")

        cols = self._columns(schema, table)
        if id_column not in cols:
            raise GatewayError(
                f"Kolom {id_column!r} tidak ada di {schema}.{table}."
            )

        valid = {
            k: v for k, v in data.items()
            if k in cols and k != id_column and k not in _SYNC_COLS
        }
        if not valid:
            return {"ok": True, "updated": 0}

        set_clause = ", ".join(f"{_ident(k)} = :{k}" for k in valid)
        params = {**valid, "_rid": record_id}
        sql = (
            f"UPDATE {_ident(schema)}.{_ident(table)} "
            f"SET {set_clause} "
            f"WHERE {_ident(id_column)} = :_rid RETURNING *"
        )
        with self._engine.begin() as conn:
            row = conn.execute(text(sql), params).fetchone()
        if row is None:
            return {"ok": True, "updated": 0}
        result = dict(row._mapping)
        return {
            "ok": True,
            "updated": 1,
            "row": {k: v for k, v in result.items() if k not in _SYNC_COLS},
        }

    def _update_row(
        self,
        schema: str,
        table: str,
        row_number: Any,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            rid = int(row_number)
        except (TypeError, ValueError):
            raise GatewayError(
                f"UPDATE_ROW butuh row_number int, dapat {row_number!r}"
            )
        if not self._table_exists(schema, table):
            raise GatewayError(f"Tabel {schema}.{table} tidak ditemukan.")

        cols = self._columns(schema, table)
        if "_row_id" not in cols:
            raise GatewayError(
                f"Tabel {schema}.{table} tidak punya kolom _row_id."
            )

        valid = {k: v for k, v in data.items() if k in cols}
        if not valid:
            return {"ok": True, "updated": 0}

        set_clause = ", ".join(f"{_ident(k)} = :{k}" for k in valid)
        params = {**valid, "_rid": rid}
        sql = (
            f"UPDATE {_ident(schema)}.{_ident(table)} "
            f"SET {set_clause} WHERE _row_id = :_rid RETURNING _row_id"
        )
        with self._engine.begin() as conn:
            row = conn.execute(text(sql), params).fetchone()
        # [FIX P1-5] Verifikasi bahwa _row_id benar-benar ada.
        if row is None:
            raise GatewayError(
                f"Record _row_id={rid} tidak ditemukan di "
                f"{schema}.{table}."
            )
        return {"ok": True, "updated": 1, "_row_id": int(row[0])}

    def _delete(
        self,
        schema: str,
        table: str,
        id_column: str | None,
        record_id: str | None,
    ) -> dict[str, Any]:
        if not id_column or record_id is None:
            raise GatewayError("DELETE butuh id_column dan record_id.")
        if not self._table_exists(schema, table):
            raise GatewayError(f"Tabel {schema}.{table} tidak ditemukan.")

        sql = (
            f"DELETE FROM {_ident(schema)}.{_ident(table)} "
            f"WHERE {_ident(id_column)} = :_rid"
        )
        with self._engine.begin() as conn:
            res = conn.execute(text(sql), {"_rid": record_id})
        return {"ok": True, "deleted": int(res.rowcount or 0)}


__all__ = ["PostgresGateway"]