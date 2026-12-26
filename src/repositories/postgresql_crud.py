# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/postgresql_crud.py
"""PostgreSQL-native CRUD facade untuk seluruh entitas ERP.

[FIX-5-ENTITAS] `_ENTITY_REGISTRY` sekarang hanya memuat entitas yang
BENAR-BENAR memetakan ke tabel fisik. Schema `transaksi` mengikuti 5
entitas yang diproduksi oleh `src/services/derivasi.py`:

    staging_master → derive_staging_rows()
    termin         → derive_termin_records()
    agen           → derive_agen_records()
    customer       → derive_customer_records()
    batch          → derive_batch_records()

Tabel downstream lama (penjualan/invoice/pembayaran/komisi/piutang/
pendapatan) sudah di-DROP CASCADE (lihat
`scripts/db/003_transaksi_tables.sql`).

`_resolve()` fail-fast untuk entity yang tidak dikenal — mencegah
runtime error tertunda saat query dijalankan.

[FIX P0-SEC] `_exposed_columns` menyembunyikan kolom sync dan
    field sensitif (`password_hash`, `failed_login_count`,
    `locked_until`, dst.).
"""
from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.core.exceptions import GatewayError
from src.database.connection import pg_engine

log = logging.getLogger(__name__)


# ============================================================
# Registry entitas fisik — schema.*.table → PK column
# ============================================================
_ENTITY_REGISTRY: dict[str, tuple[str, str, str]] = {
    # --- security.* (Spreadsheet A) ---
    "user":             ("security", "users",            "user_id"),
    "role":             ("security", "role",             "role_id"),
    "permission":       ("security", "permission",       "permission_id"),
    "role_permission":  ("security", "role_permission",  "role_permission_id"),
    "user_role":        ("security", "user_role",        "user_role_id"),
    "user_scope":       ("security", "user_scope",       "scope_id"),
    "request":          ("security", "request",          "request_id"),
    "output":           ("security", "output",           "output_id"),
    "chat_log":         ("security", "chat_log",         "chat_log_id"),
    "audit_log":        ("security", "audit_log",        "audit_id"),
    "setting":          ("security", "setting",          "setting_id"),
    "reference":        ("security", "reference",        "reference_id"),
    "intent_pattern":   ("security", "intent_pattern",   "_pattern_id"),

    # --- transaksi.* — 5 entitas sesuai `derivasi.py` ---
    "staging_master":   ("transaksi", "staging_master",  "master_id"),
    "termin":           ("transaksi", "termin",          "termin_id"),
    "agen":             ("transaksi", "agen",            "agen_id"),
    "customer":         ("transaksi", "customer",        "customer_id"),
    "batch":            ("transaksi", "batch",           "batch_id"),

    # --- operasional.* ---
    "produksi":         ("operasional", "produksi",      "_row_id"),
    "cctv":             ("operasional", "cctv",          "_row_id"),
    "pengiriman":       ("operasional", "pengiriman",    "_row_id"),
    "riject":           ("operasional", "riject",        "_row_id"),
}


# Aliases semantik → key canonical di `_ENTITY_REGISTRY`.
# Hanya alias yang menunjuk entitas fisik yang dipertahankan.
_ENTITY_ALIASES: dict[str, str] = {
    "users":        "user",
    "production":   "produksi",
    "delivery":     "pengiriman",
    "reject":       "riject",
}


_SYNC_COLS: frozenset[str] = frozenset({
    "_sync_updated_at", "_sync_hash", "_sync_origin",
})

# [FIX P0-SEC] Field sensitif yang TIDAK boleh diekspos.
_SENSITIVE_FIELDS: frozenset[str] = frozenset({
    "password_hash",
    "password",
    "failed_login_count",
    "locked_until",
    "internal_notes",
    "secret",
    "api_key",
    "token",
})

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _ident(name: str) -> str:
    if not _IDENT_RE.match(str(name or "")):
        raise GatewayError(f"Identifier tidak valid: {name!r}")
    return '"' + name + '"'


class PostgreSQLCrud:
    def __init__(self, engine: Engine | None = None):
        self._engine = engine or pg_engine

    @staticmethod
    def _resolve(entity: str) -> tuple[str, str, str]:
        raw = str(entity or "").strip().lower()
        if not raw:
            raise GatewayError("entity wajib diisi.")
        key = _ENTITY_ALIASES.get(raw, raw)
        if key not in _ENTITY_REGISTRY:
            raise GatewayError(f"Entity tidak dikenal: {entity!r}")
        return _ENTITY_REGISTRY[key]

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
        """[FIX P0-SEC] Sembunyikan kolom sync + field sensitif."""
        cols = self._columns(schema, table)
        return [
            c for c in cols
            if c not in _SYNC_COLS and c not in _SENSITIVE_FIELDS
        ]

    def read_all(
        self,
        entity: str,
        *,
        filters: dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        schema, table, _id = self._resolve(entity)
        cols = self._exposed_columns(schema, table)
        if not cols:
            return []
        sql = (
            f"SELECT {', '.join(_ident(c) for c in cols)} "
            f"FROM {_ident(schema)}.{_ident(table)}"
        )
        params: dict[str, Any] = {}
        if filters:
            conds: list[str] = []
            for i, (k, v) in enumerate(filters.items()):
                if k not in cols:
                    continue
                pname = f"f{i}"
                conds.append(f"{_ident(k)} = :{pname}")
                params[pname] = v
            if conds:
                sql += " WHERE " + " AND ".join(conds)
        if limit is not None:
            try:
                sql += f" LIMIT {int(limit)}"
            except (TypeError, ValueError):
                pass
        with self._engine.connect() as conn:
            rows = conn.execute(text(sql), params).fetchall()
        return [dict(r._mapping) for r in rows]

    def read_one(self, entity: str, record_id: Any) -> dict[str, Any] | None:
        schema, table, id_col = self._resolve(entity)
        cols = self._exposed_columns(schema, table)
        if not cols:
            return None
        sql = (
            f"SELECT {', '.join(_ident(c) for c in cols)} "
            f"FROM {_ident(schema)}.{_ident(table)} "
            f"WHERE {_ident(id_col)} = :rid LIMIT 1"
        )
        with self._engine.connect() as conn:
            row = conn.execute(text(sql), {"rid": record_id}).fetchone()
        return dict(row._mapping) if row else None

    def create(self, entity: str, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict) or not data:
            raise GatewayError("Data CREATE wajib dict tidak kosong.")
        schema, table, _id = self._resolve(entity)
        cols = self._columns(schema, table)
        valid = {k: v for k, v in data.items() if k in cols}
        if not valid:
            raise GatewayError(
                f"Tidak ada kolom valid untuk {schema}.{table}: "
                f"{sorted(data.keys())}"
            )
        col_list = ", ".join(_ident(k) for k in valid)
        placeholders = ", ".join(f":{k}" for k in valid)
        sql = (
            f"INSERT INTO {_ident(schema)}.{_ident(table)} "
            f"({col_list}) VALUES ({placeholders}) RETURNING *"
        )
        with self._engine.begin() as conn:
            row = conn.execute(text(sql), valid).fetchone()
        result = dict(row._mapping) if row else {}
        return {
            k: v for k, v in result.items()
            if k not in _SYNC_COLS and k not in _SENSITIVE_FIELDS
        }

    def update(
        self,
        entity: str,
        record_id: Any,
        data: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not isinstance(data, dict) or not data:
            raise GatewayError("Data UPDATE wajib dict tidak kosong.")
        schema, table, id_col = self._resolve(entity)
        cols = self._columns(schema, table)
        valid = {k: v for k, v in data.items() if k in cols and k != id_col}
        if not valid:
            return None
        set_clause = ", ".join(f"{_ident(k)} = :{k}" for k in valid)
        params = {**valid, "_rid": record_id}
        sql = (
            f"UPDATE {_ident(schema)}.{_ident(table)} "
            f"SET {set_clause} WHERE {_ident(id_col)} = :_rid RETURNING *"
        )
        with self._engine.begin() as conn:
            row = conn.execute(text(sql), params).fetchone()
        if row is None:
            return None
        result = dict(row._mapping)
        return {
            k: v for k, v in result.items()
            if k not in _SYNC_COLS and k not in _SENSITIVE_FIELDS
        }

    def delete(self, entity: str, record_id: Any) -> int:
        schema, table, id_col = self._resolve(entity)
        sql = (
            f"DELETE FROM {_ident(schema)}.{_ident(table)} "
            f"WHERE {_ident(id_col)} = :rid"
        )
        with self._engine.begin() as conn:
            res = conn.execute(text(sql), {"rid": record_id})
        return int(res.rowcount or 0)

    @staticmethod
    def entities() -> list[str]:
        return sorted(_ENTITY_REGISTRY.keys())

    @staticmethod
    def aliases() -> dict[str, str]:
        return dict(_ENTITY_ALIASES)

    @staticmethod
    def table_of(entity: str) -> tuple[str, str, str]:
        return PostgreSQLCrud._resolve(entity)


PgCrudRepository = PostgreSQLCrud
PostgresqlCrudRepository = PostgreSQLCrud


__all__ = [
    "PostgreSQLCrud",
    "PgCrudRepository",
    "PostgresqlCrudRepository",
]