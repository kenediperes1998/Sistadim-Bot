# /home/nitesane98/Documents/Sistadim-ERP/src/sync/upsert_engine.py
"""PULL: Sheets → PostgreSQL.

Mode:
- Source A : UPSERT by logical key (ID-based).
- Source B : REPLACE staging_master per agen.
             [CHANGE-SYNC-STAGING-ONLY] Sync TIDAK lagi menurunkan tabel
             downstream. Setelah seluruh sheet selesai di-sync, jalankan
             script derivasi terpisah untuk merebuild 4 tabel turunan
             (termin, agen, customer, batch) dari staging_master.
- Source C : REPLACE per shift/sheet (_source_sheet).

Anti-loop: pull selalu SET LOCAL sync.origin = 'SHEETS'.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .conflict import LastWriteWins
from .idempotency import IdempotencyStore
from .mapping import (
    B_SOURCE,
    B_SOURCE_TABLES,
    B_TARGETS,
    C_SOURCE,
    C_TARGETS,
    MAPPINGS,
    STAGING_MASTER,
    TableMapping,
    columns_for,
    is_seed_only,
    quoted_columns,
)
from .outbox import OutboxRepository
from .sheets_client import SheetsClient

log = logging.getLogger(__name__)

_SYNC_COLS = ("_sync_updated_at", "_sync_hash", "_sync_origin")

_B_TRANSACTION_COLUMN_COUNT = 17

# ============================================================
# [ENTITAS] Urutan DELETE per agen — hanya staging_master
# ============================================================
_FK_DELETE_ORDER: tuple[str, ...] = ()


def _hash_row(row: dict[str, Any]) -> str:
    payload = json.dumps(row, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _hash_values(values: list[list[Any]]) -> str:
    payload = json.dumps(values, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_ID_DECIMAL_RE = re.compile(r"^-?\d+,\d{1,2}$")
_ID_LEADING_ZERO_DECIMAL_RE = re.compile(r"^-?0,\d+$")


def _coerce_numeric_string(value: str) -> Any:
    if _ID_DECIMAL_RE.match(value) or _ID_LEADING_ZERO_DECIMAL_RE.match(value):
        try:
            return float(value.replace(",", "."))
        except (ValueError, TypeError):
            return value
    return value


def _normalize(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        s = value.strip()
        if s == "":
            return None
        return _coerce_numeric_string(s)
    return value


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
        row = {
            header[i]: _normalize(raw[i] if i < len(raw) else None)
            for i in range(len(header))
        }
        rows.append(row)
    return header, rows


def _split_b_rows(
    values: list[list[Any]],
) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    """Split Spreadsheet B: header A–Q + rows + extra catatan luar A–Q."""
    if not values:
        return [], [], []

    header_full = [str(c).strip() for c in values[0]]
    header_raw = header_full[:_B_TRANSACTION_COLUMN_COUNT]

    seen: dict[str, int] = {}
    header: list[str] = []
    for i, h in enumerate(header_raw):
        key = str(h).strip()
        if not key:
            key = "TANGGAL" if i == 0 else f"__EMPTY_{i}__"
        if key in seen:
            seen[key] += 1
            header.append(f"{key}_{seen[key]}")
        else:
            seen[key] = 1
            header.append(key)

    rows: list[dict[str, Any]] = []
    extra_catatan: list[str] = []

    for raw in values[1:]:
        row = {
            header[i]: _normalize(raw[i] if i < len(raw) else None)
            for i in range(len(header))
        }
        extra_parts: list[str] = []
        for c in raw[_B_TRANSACTION_COLUMN_COUNT:]:
            text_value = str(c).strip() if c is not None else ""
            if text_value:
                extra_parts.append(text_value)
        extra_catatan.append(" | ".join(extra_parts))
        rows.append(row)

    return header, rows, extra_catatan


class UpsertEngine:
    def __init__(
        self,
        engine: Engine,
        sheets_by_source: dict[str, SheetsClient],
        idempotency: IdempotencyStore,
        outbox: OutboxRepository,
        pg_authoritative: bool = True,
    ):
        self.engine = engine
        self.sheets = sheets_by_source
        self.idempotency = idempotency
        self.outbox = outbox
        self.lww = LastWriteWins(pg_authoritative=pg_authoritative)
        self._anomalies: list[str] = []

    # ------------------------------------------------------------------
    # PUBLIC
    # ------------------------------------------------------------------
    def pull_source(self, source: str) -> int:
        src = str(source or "").strip().upper()
        if src == "A":
            return self._pull_source_a()
        if src == "B":
            return self._pull_source_b()
        if src == "C":
            return self._pull_source_c()
        raise ValueError(f"Source tidak dikenal: {source!r}")

    # ------------------------------------------------------------------
    # A — UPSERT by ID
    # ------------------------------------------------------------------
    def _pull_source_a(self) -> int:
        total = 0
        for mapping in MAPPINGS:
            if mapping.source != "A":
                continue
            if is_seed_only(mapping.sheet):
                log.info(
                    "PULL %s: skip (seed-only; authoritative dari kode).",
                    mapping.sheet,
                )
                continue
            try:
                total += self.pull_sheet(mapping)
            except Exception as exc:
                log.exception("pull_sheet A '%s' gagal: %s", mapping.sheet, exc)
                self._anomalies.append(
                    f"[A/{mapping.sheet}] pull_sheet gagal: {exc}"
                )
        return total

    def _get_sheet_revision(self, *, source: str, sheet_name: str) -> str | None:
        try:
            with self.engine.connect() as conn:
                row = conn.execute(
                    text(
                        "SELECT revision_token FROM sync.sheet_state "
                        "WHERE source = :s AND sheet_name = :sh"
                    ),
                    {"s": source, "sh": sheet_name},
                ).fetchone()
        except Exception as exc:
            log.warning(
                "Gagal baca sheet_state source=%s sheet=%s: %s",
                source, sheet_name, exc,
            )
            return None
        return str(row[0]) if row and row[0] is not None else None

    # ------------------------------------------------------------------
    # B — REPLACE staging_master per agen (STAGING-ONLY)
    # ------------------------------------------------------------------
    def _pull_source_b(self) -> int:
        client = self.sheets.get(B_SOURCE)
        if client is None:
            log.warning("Tidak ada client untuk source %s", B_SOURCE)
            return 0

        from src.sync.transforms import spreadsheet_b as tx_b

        total = 0
        audit_now = _now_iso()
        try:
            sheets = client.list_tabs()
        except Exception as exc:
            log.exception("Gagal LIST_SHEETS source B: %s", exc)
            return 0

        for agen in sheets:
            try:
                values = client.read_tab(agen)
            except Exception as exc:
                log.warning("READ tab B '%s' gagal: %s", agen, exc)
                self._anomalies.append(f"[B/{agen}] READ tab gagal: {exc}")
                continue

            if len(values) < 2:
                revision = f"B:{agen}:empty"
                previous = self._get_sheet_revision(source="B", sheet_name=agen)
                if previous == revision:
                    log.info(
                        "PULL B/%s: 0 baris berubah (kosong, revisi sama).",
                        agen,
                    )
                    continue
                try:
                    self._clear_agen(agen)
                except Exception as exc:
                    msg = f"[B/{agen}] clear gagal: {exc}"
                    log.exception(msg)
                    self._anomalies.append(msg)
                    continue
                self._record_pull_state(
                    source="B", sheet_name=agen, revision=revision,
                )
                log.info(
                    "PULL B/%s: 0 baris berubah (sheet kosong → clear).",
                    agen,
                )
                continue

            new_revision = f"B:{agen}:{_hash_values(values)}"
            previous = self._get_sheet_revision(source="B", sheet_name=agen)
            if previous == new_revision:
                log.info(
                    "PULL B/%s: 0 baris berubah (revisi sama).",
                    agen,
                )
                continue

            header, rows, extra_catatan = _split_b_rows(values)

            try:
                staging_rows, anomalies = tx_b.build_staging_master(
                    header, rows,
                    agen_name=agen,
                    audit_now=audit_now,
                    extra_catatan=extra_catatan,
                )
            except Exception as exc:
                msg = f"[B/{agen}] build_staging_master gagal: {exc}"
                log.exception(msg)
                self._anomalies.append(msg)
                continue
            self._anomalies.extend(anomalies)

            if not staging_rows:
                has_raw_data = len(rows) > 0
                header_incomplete = any(
                    "Header Spreadsheet B tidak lengkap" in a
                    for a in anomalies
                )
                if has_raw_data and header_incomplete:
                    msg = (
                        f"[{agen}] ABORT: build_staging_master menghasilkan "
                        f"0 baris padahal sumber berisi {len(rows)} baris. "
                        f"Data tidak diubah."
                    )
                    log.error(msg)
                    self._anomalies.append(msg)
                    self._record_pull_state(
                        source="B", sheet_name=agen,
                        revision=f"B:{agen}:aborted",
                    )
                    log.info(
                        "PULL B/%s: 0 baris berubah (ABORT, data tidak diubah).",
                        agen,
                    )
                else:
                    log.info(
                        "PULL B/%s: 0 baris berubah (tidak ada data valid).",
                        agen,
                    )
                continue

            try:
                with self.engine.begin() as conn:
                    conn.execute(text("SET LOCAL sync.origin = 'SHEETS'"))
                    self._clear_agen_with_conn(conn, agen)
                    staging_ids = self._insert_staging_returning_ids(
                        conn, staging_rows,
                    )
            except Exception as exc:
                msg = f"[B/{agen}] REPLACE staging_master gagal: {exc}"
                log.exception(msg)
                self._anomalies.append(msg)
                continue

            n = len(staging_ids)
            total += n

            log.info("PULL B/%s: %d baris berubah.", agen, n)

            try:
                from src.services.derive_worker import DeriveWorker
                derive_result = DeriveWorker(self.engine).derive_agen(agen)
                log.info(
                    "DERIVE B/%s: status=%s rows=%s batches=%s termin_hari=%s",
                    agen,
                    derive_result.get("status"),
                    derive_result.get("rows"),
                    derive_result.get("batches"),
                    derive_result.get("termin_hari"),
                )
            except Exception as exc:
                msg = f"[B/{agen}] derive_worker gagal: {exc}"
                log.exception(msg)
                self._anomalies.append(msg)

            self._record_pull_state(
                source="B", sheet_name=agen,
                revision=new_revision,
            )

        return total

    # ------------------------------------------------------------------
    # C — REPLACE per shift/sheet
    # ------------------------------------------------------------------
    def _pull_source_c(self) -> int:
        """Sync Spreadsheet C → tabel operasional — REPLACE per `_source_sheet`."""
        client = self.sheets.get(C_SOURCE)
        if client is None:
            log.warning("Tidak ada client untuk source %s", C_SOURCE)
            return 0

        from src.sync.transforms import spreadsheet_c as tx_c

        spreadsheet_title: str | None = None
        try:
            spreadsheet_title = client.title()
            log.info("Spreadsheet C judul=%r", spreadsheet_title)
        except Exception as exc:
            log.warning("Gagal ambil judul Spreadsheet C (%s)", exc)

        total = 0
        try:
            sheets = client.list_tabs()
        except Exception as exc:
            log.exception("Gagal LIST_SHEETS source C: %s", exc)
            return 0

        for shift_sheet in sheets:
            if tx_c.is_master_sheet(shift_sheet):
                log.info("Skip tab C master: %r", shift_sheet)
                continue
            day, shift_label = tx_c.parse_sheet_day_shift(shift_sheet)
            if day is None or shift_label is None:
                log.info("Skip tab C bukan shift: %r", shift_sheet)
                continue

            try:
                values = client.read_tab(shift_sheet)
            except Exception as exc:
                log.warning("READ tab C '%s' gagal: %s", shift_sheet, exc)
                self._anomalies.append(
                    f"[C/{shift_sheet}] READ tab gagal: {exc}"
                )
                continue

            if not values:
                revision = f"C:{shift_sheet}:empty"
                previous = self._get_sheet_revision(
                    source="C", sheet_name=shift_sheet,
                )
                if previous == revision:
                    log.info(
                        "PULL C/%s: 0 baris berubah (kosong, revisi sama).",
                        shift_sheet,
                    )
                    continue

                for table in C_TARGETS:
                    info = C_TARGETS[table]
                    try:
                        self._replace_rows(
                            schema=info["schema"],
                            table=info["table"],
                            delete_filters={"_source_sheet": shift_sheet},
                            rows=[],
                        )
                    except Exception as exc:
                        msg = (
                            f"[C/{shift_sheet}/{info['schema']}.{info['table']}] "
                            f"REPLACE (kosong) gagal: {exc}"
                        )
                        log.exception(msg)
                        self._anomalies.append(msg)

                self._record_pull_state(
                    source="C", sheet_name=shift_sheet,
                    revision=revision,
                )
                log.info(
                    "PULL C/%s: 0 baris berubah (sheet kosong → clear).",
                    shift_sheet,
                )
                continue

            new_revision = f"C:{shift_sheet}:{_hash_values(values)}"
            previous = self._get_sheet_revision(
                source="C", sheet_name=shift_sheet,
            )
            if previous == new_revision:
                log.info(
                    "PULL C/%s: 0 baris berubah (revisi sama).",
                    shift_sheet,
                )
                continue

            try:
                rows_by_table, anomalies = tx_c.transform_sheet(
                    shift_sheet,
                    values,
                    spreadsheet_title=spreadsheet_title,
                )
            except Exception as exc:
                msg = f"[C/{shift_sheet}] transform_sheet gagal: {exc}"
                log.exception(msg)
                self._anomalies.append(msg)
                continue
            self._anomalies.extend(anomalies)

            has_raw_data = len(values) > 1
            all_targets_empty = all(
                not table_rows for table_rows in rows_by_table.values()
            )
            period_invalid = any(
                "Tanggal/shift tidak dapat ditentukan" in a
                for a in anomalies
            )

            if has_raw_data and (all_targets_empty or period_invalid):
                msg = (
                    f"[{shift_sheet}] ABORT REPLACE: transform mengembalikan "
                    f"0 baris padahal sumber berisi {len(values) - 1} baris data. "
                    f"Data PostgreSQL untuk shift ini TIDAK dihapus."
                )
                log.error(msg)
                self._anomalies.append(msg)
                self._record_pull_state(
                    source="C", sheet_name=shift_sheet,
                    revision=f"C:{shift_sheet}:aborted",
                )
                log.info(
                    "PULL C/%s: 0 baris berubah (ABORT, data tidak diubah).",
                    shift_sheet,
                )
                continue

            if all_targets_empty:
                self._record_pull_state(
                    source="C", sheet_name=shift_sheet,
                    revision=new_revision,
                )
                log.info(
                    "PULL C/%s: 0 baris berubah (tidak ada data valid).",
                    shift_sheet,
                )
                continue

            sheet_changed = 0
            for table, table_rows in rows_by_table.items():
                info = C_TARGETS[table]
                try:
                    n = self._replace_rows(
                        schema=info["schema"],
                        table=info["table"],
                        delete_filters={"_source_sheet": shift_sheet},
                        rows=table_rows,
                    )
                    sheet_changed += n
                except Exception as exc:
                    msg = (
                        f"[C/{shift_sheet}/{info['schema']}.{info['table']}] "
                        f"REPLACE gagal (rows={len(table_rows)}): {exc}"
                    )
                    log.exception(msg)
                    self._anomalies.append(msg)

            total += sheet_changed

            log.info(
                "PULL C/%s: %d baris berubah.",
                shift_sheet, sheet_changed,
            )

            self._record_pull_state(
                source="C", sheet_name=shift_sheet,
                revision=new_revision,
            )

        return total

    # ------------------------------------------------------------------
    # Helper: source B — clear staging_master untuk agen
    # ------------------------------------------------------------------
    def _clear_agen(self, agen: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("SET LOCAL sync.origin = 'SHEETS'"))
            self._clear_agen_with_conn(conn, agen)

    # ==================================================================
    # [FIX-5-ENTITAS] _clear_agen_with_conn()
    #
    # Sebelumnya: iterasi `_FK_DELETE_ORDER` untuk menghapus 6 tabel
    # downstream (pendapatan → pembayaran → piutang → komisi →
    # invoice → penjualan), lalu `staging_master` terakhir.
    #
    # Sekarang: schema `transaksi` hanya memuat 5 tabel fisik
    # (staging_master, termin, agen, customer, batch). Tabel
    # termin/agen/customer/batch bersifat GLOBAL — direbuild terpisah
    # dari `staging_master` via script derivasi, dan TIDAK memiliki
    # kolom `nama_agen` yang perlu di-clear per agen.
    #
    # Karena itu `_clear_agen_with_conn` cukup menghapus
    # `staging_master` untuk agen tersebut.
    # ==================================================================
    def _clear_agen_with_conn(self, conn, agen: str) -> None:
        """Bersihkan `staging_master` untuk satu agen.

        Tidak ada FK dari tabel lain ke `staging_master` setelah
        6 tabel downstream di-DROP CASCADE (lihat 003_transaksi_tables.sql).
        Tabel termin/agen/customer/batch bersifat global dan tidak
        perlu di-clear per agen.
        """
        conn.execute(
            text(
                f'DELETE FROM {STAGING_MASTER["schema"]}'
                f'.{STAGING_MASTER["table"]} WHERE nama_agen = :a'
            ),
            {"a": agen},
        )

    def _insert_staging_returning_ids(
        self,
        conn,
        staging_rows: list[dict[str, Any]],
    ) -> list[int]:
        """Insert staging_master rows, kembalikan master_id.

        [FIX-XLSX] PK `staging_master` bernama `master_id` (bukan `id`).
        """
        schema = STAGING_MASTER["schema"]
        table = STAGING_MASTER["table"]
        cols = list(STAGING_MASTER["columns"])
        col_list = ", ".join(f'"{c}"' for c in cols)
        placeholders = ", ".join(f":{c}" for c in cols)
        sql = text(
            f"INSERT INTO {schema}.{table} ({col_list}) "
            f"VALUES ({placeholders}) RETURNING master_id"
        )
        ids: list[int] = []
        for row in staging_rows:
            params = {c: row.get(c) for c in cols}
            result = conn.execute(sql, params).fetchone()
            ids.append(int(result[0]))
        return ids

    def _insert_rows(
        self,
        *,
        schema: str,
        table: str,
        rows: list[dict[str, Any]],
    ) -> int:
        if not rows:
            return 0
        cols = columns_for(schema, table)
        if not cols:
            log.warning("COLUMNS kosong untuk %s.%s.", schema, table)
            return 0

        quoted_cols = quoted_columns(schema, table)

        def q(c: str) -> str:
            return f'"{c}"' if c in quoted_cols else c

        valid_rows: list[dict[str, Any]] = []
        for row in rows:
            filtered = {k: row.get(k) for k in cols if k in row}
            if not filtered:
                continue
            filtered["_sync_updated_at"] = datetime.now(timezone.utc)
            filtered["_sync_hash"] = _hash_row(filtered)
            filtered["_sync_origin"] = "SHEETS"
            valid_rows.append(filtered)
        if not valid_rows:
            return 0

        insert_cols = list(valid_rows[0].keys())
        param_names = [f"p{i}" for i in range(len(insert_cols))]
        placeholders = ", ".join(f":{p}" for p in param_names)
        quoted_insert_cols = ", ".join(q(c) for c in insert_cols)
        sql = text(
            f"INSERT INTO {schema}.{table} ({quoted_insert_cols}) "
            f"VALUES ({placeholders}) ON CONFLICT DO NOTHING"
        )

        with self.engine.begin() as conn:
            conn.execute(text("SET LOCAL sync.origin = 'SHEETS'"))
            for row in valid_rows:
                params = {
                    param_names[i]: row.get(insert_cols[i])
                    for i in range(len(insert_cols))
                }
                conn.execute(sql, params)
        return len(valid_rows)

    # ------------------------------------------------------------------
    # A — pull_sheet (UPSERT)
    # ------------------------------------------------------------------
    def pull_sheet(self, mapping: TableMapping) -> int:
        client = self.sheets.get(mapping.source)
        if client is None:
            log.warning("Tidak ada client untuk source %s", mapping.source)
            return 0

        values = client.read_tab(mapping.sheet)
        if len(values) < 2:
            self._record_pull_state(
                source=mapping.source, sheet_name=mapping.sheet,
                revision=f"{mapping.source}:{mapping.sheet}:empty",
            )
            return 0

        header = [str(c).strip() for c in values[0]]
        cols = columns_for(mapping.schema, mapping.table)
        if not cols:
            log.warning("Tabel %s.%s tidak ada di COLUMNS.",
                        mapping.schema, mapping.table)
            return 0

        from .config import positional_map

        positional = positional_map(mapping.schema, mapping.table)
        if positional is not None:
            idx = {}
            for i, col_name in enumerate(positional):
                if col_name is None:
                    continue
                idx[col_name] = i
        else:
            upper_header = {
                str(h).strip().upper(): i for i, h in enumerate(header)
            }
            idx = {}
            for col in cols:
                pos = upper_header.get(str(col).strip().upper())
                if pos is not None:
                    idx[col] = pos

        revision = f"{mapping.source}:{mapping.sheet}:{_hash_values(values)}"
        changed = 0
        marked_keys: list[dict[str, Any]] = []

        with self.engine.begin() as conn:
            conn.execute(text("SET LOCAL sync.origin = 'SHEETS'"))
            for raw in values[1:]:
                if not raw or all(str(c).strip() == "" for c in raw):
                    continue
                row = {
                    name: _normalize(raw[i] if i < len(raw) else None)
                    for name, i in idx.items()
                }
                key = {k: row.get(k) for k in mapping.logical_key}
                if any(v is None for v in key.values()):
                    continue
                if self.idempotency.seen(key, "PULL", revision):
                    continue
                if self.outbox.has_pending_for_key(
                    mapping.schema, mapping.table, key,
                ):
                    continue
                applied = self._upsert_row(conn, mapping, row, key)
                if applied:
                    changed += 1
                marked_keys.append(key)

        for key in marked_keys:
            try:
                self.idempotency.mark(key, "PULL", revision)
            except Exception as exc:
                log.warning(
                    "Gagal mark idempotency %s.%s key=%s: %s",
                    mapping.schema, mapping.table, key, exc,
                )

        self._record_pull_state(
            source=mapping.source, sheet_name=mapping.sheet,
            revision=revision,
        )
        log.info("PULL %s: %d baris berubah.", mapping.sheet, changed)
        return changed

    # ------------------------------------------------------------------
    # REPLACE helper (dipakai source C dan legacy)
    # ------------------------------------------------------------------
    def _replace_rows(
        self,
        *,
        schema: str,
        table: str,
        delete_filters: dict[str, Any],
        rows: list[dict[str, Any]],
    ) -> int:
        cols = columns_for(schema, table)
        if not cols:
            log.warning("COLUMNS kosong untuk %s.%s.", schema, table)
            return 0

        quoted_cols = quoted_columns(schema, table)

        def q(c: str) -> str:
            return f'"{c}"' if c in quoted_cols else c

        def _sort_key(row: dict[str, Any]) -> tuple[int, str]:
            val = row.get("tanggal")
            if val is None:
                return (1, "")
            return (0, str(val))

        rows = sorted(rows, key=_sort_key)

        try:
            with self.engine.begin() as conn:
                conn.execute(text("SET LOCAL sync.origin = 'SHEETS'"))

                where_parts: list[str] = []
                params_del: dict[str, Any] = {}
                for i, (k, v) in enumerate(delete_filters.items()):
                    pname = f"d_{i}"
                    where_parts.append(f"{q(k)} = :{pname}")
                    params_del[pname] = v
                if where_parts:
                    sql_del = (
                        f"DELETE FROM {schema}.{table} WHERE "
                        + " AND ".join(where_parts)
                    )
                    conn.execute(text(sql_del), params_del)

                if not rows:
                    return 0

                valid_rows: list[dict[str, Any]] = []
                for row in rows:
                    filtered = {k: row.get(k) for k in cols if k in row}
                    if not filtered:
                        continue
                    filtered["_sync_updated_at"] = datetime.now(timezone.utc)
                    filtered["_sync_hash"] = _hash_row(filtered)
                    filtered["_sync_origin"] = "SHEETS"
                    valid_rows.append(filtered)

                if not valid_rows:
                    return 0

                insert_cols = list(valid_rows[0].keys())
                param_names = [f"p{i}" for i in range(len(insert_cols))]
                placeholders = ", ".join(f":{p}" for p in param_names)
                quoted_insert_cols = ", ".join(q(c) for c in insert_cols)

                sql_ins = (
                    f"INSERT INTO {schema}.{table} ({quoted_insert_cols}) "
                    f"VALUES ({placeholders}) "
                    f"ON CONFLICT DO NOTHING"
                )

                for row in valid_rows:
                    params = {
                        param_names[i]: row.get(insert_cols[i])
                        for i in range(len(insert_cols))
                    }
                    conn.execute(text(sql_ins), params)

            return len(valid_rows)
        except Exception as exc:
            log.exception(
                "REPLACE %s.%s gagal (delete_filters=%s, rows=%d): %s",
                schema, table, delete_filters, len(rows), exc,
            )
            raise

    # ------------------------------------------------------------------
    # UPSERT A
    # ------------------------------------------------------------------
    def _upsert_row(
        self,
        conn,
        mapping: TableMapping,
        row: dict[str, Any],
        key: dict[str, Any],
    ) -> bool:
        return self._upsert_row_raw(
            conn, mapping.schema, mapping.table, mapping.logical_key, row,
        )

    def _upsert_row_raw(
        self,
        conn,
        schema: str,
        table: str,
        logical_key: tuple[str, ...],
        row: dict[str, Any],
    ) -> bool:
        cols_available = set(columns_for(schema, table))
        cols = [c for c in row.keys()
                if c in cols_available and c not in _SYNC_COLS]
        if not cols:
            return False

        quoted_cols = quoted_columns(schema, table)

        def q(c: str) -> str:
            return f'"{c}"' if c in quoted_cols else c

        where_parts = []
        params_key: dict[str, Any] = {}
        for i, k in enumerate(logical_key):
            pname = f"lk_{i}"
            where_parts.append(f"{q(k)} IS NOT DISTINCT FROM :{pname}")
            params_key[pname] = row.get(k)
        where = " AND ".join(where_parts)

        existing = conn.execute(
            text(f"SELECT _sync_hash FROM {schema}.{table} WHERE {where} LIMIT 1"),
            params_key,
        ).fetchone()

        new_hash = _hash_row(row)
        if existing is not None and existing[0] == new_hash:
            return False

        now = datetime.now(timezone.utc)
        insert_cols = cols + ["_sync_updated_at", "_sync_hash", "_sync_origin"]
        param_names = [f"p_{i}" for i in range(len(cols))]
        placeholders = [f":{name}" for name in param_names]
        placeholders += [":_u", ":_h", ":_o"]
        quoted = ", ".join(q(c) for c in insert_cols)
        update_set = ", ".join(f"{q(c)} = EXCLUDED.{q(c)}" for c in cols)
        conflict_cols = ", ".join(q(c) for c in logical_key)

        params: dict[str, Any] = {
            param_names[i]: row.get(cols[i]) for i in range(len(cols))
        }
        params.update({"_u": now, "_h": new_hash, "_o": "SHEETS"})

        conn.execute(
            text(
                f"INSERT INTO {schema}.{table} ({quoted}) "
                f"VALUES ({', '.join(placeholders)}) "
                f"ON CONFLICT ({conflict_cols}) DO UPDATE SET "
                f"{update_set}, "
                f"_sync_updated_at = EXCLUDED._sync_updated_at, "
                f"_sync_hash = EXCLUDED._sync_hash, "
                f"_sync_origin = EXCLUDED._sync_origin"
            ),
            params,
        )
        return True

    def _record_pull_state(
        self,
        *,
        source: str,
        sheet_name: str,
        revision: str,
    ) -> None:
        try:
            with self.engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO sync.sheet_state"
                        "(source, sheet_name, last_pull_at, revision_token) "
                        "VALUES (:s, :sh, now(), :r) "
                        "ON CONFLICT (source, sheet_name) DO UPDATE SET "
                        "last_pull_at = now(), "
                        "revision_token = EXCLUDED.revision_token"
                    ),
                    {"s": source, "sh": sheet_name, "r": revision},
                )
        except Exception as exc:
            log.warning(
                "Gagal catat sheet_state source=%s sheet=%s: %s",
                source, sheet_name, exc,
            )

    @property
    def anomalies(self) -> list[str]:
        return list(self._anomalies)


__all__ = ["UpsertEngine"]