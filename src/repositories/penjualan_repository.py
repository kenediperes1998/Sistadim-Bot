# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/penjualan_repository.py
"""Repository penjualan — derived view dari `transaksi.v_ledger_b`.

[FOKUS A] Laporan penjualan membaca view kanonik `transaksi.v_ledger_b`
yang join 5 entitas (staging_master, batch, agen, termin, customer).
Materialisasi dilakukan oleh `src.services.derive_worker`.

  - READ  : SELECT dari `transaksi.v_ledger_b` per agen.
  - WRITE : langsung ke `transaksi.staging_master` (source of truth),
            lalu trigger re-derivasi via `DeriveWorker.derive_agen`
            agar batch_id + view konsisten.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from src.database.connection import pg_engine
from src.database.exceptions import DatabaseValidationError

_log = logging.getLogger(__name__)


class PenjualanRepository:
    """Repository penjualan (derived dari `transaksi.v_ledger_b`)."""

    SCHEMA = "transaksi"
    TABLE = "staging_master"
    VIEW = "v_ledger_b"
    ID_COLUMN = "master_id"

    DATE_COLUMN = "tanggal"
    CUSTOMER_COLUMN = "nama_agen"
    KEY_COLUMNS = ("tanggal", "nama_agen", "nama_customer")
    PRODUCT_COLUMNS = ("kristal", "serut")

    WRITABLE_COLUMNS = (
        "tanggal", "nama_agen", "nama_customer",
        "kristal", "serut", "harga", "jumlah",
        "pengiriman", "catatan",
        "create_by", "create_at", "update_by", "update_at",
    )

    READONLY_COLUMNS = (
        "master_id", "total_invoice", "jatuh_tempo", "pembayaran",
        "status_invoice", "piutang_berjalan", "komisi",
        "debit", "kredit", "saldo",
    )

    SYNC_COLUMNS = ("_sync_updated_at", "_sync_hash", "_sync_origin")

    PUBLIC_HEADERS = tuple(WRITABLE_COLUMNS) + ("total",)

    WORKSHEET_NAME = None

    def __init__(
        self,
        connection=None,
        worksheet_name: str | None = None,
    ):
        if connection is not None:
            _log.warning(
                "PenjualanRepository(connection=...) sudah deprecated sejak "
                "A.3; handle legacy diabaikan (pg_engine digunakan)."
            )
        self._engine = pg_engine
        self.worksheet_name: str | None = None
        if worksheet_name:
            self.select_worksheet(worksheet_name)

    # --------------------------------------------------------------- #
    # Helper internal
    # --------------------------------------------------------------- #
    def _full_table(self) -> str:
        return f"{self.SCHEMA}.{self.TABLE}"

    def _filter_payload(self, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise DatabaseValidationError("Data penjualan harus berupa dict.")
        readonly_hit = [
            k for k in data
            if k in self.READONLY_COLUMNS or k in self.SYNC_COLUMNS
        ]
        if readonly_hit:
            raise DatabaseValidationError(
                "Kolom read-only/internal tidak boleh ditulis: "
                + ", ".join(readonly_hit)
            )
        unknown = [key for key in data if key not in self.WRITABLE_COLUMNS]
        if unknown:
            raise DatabaseValidationError(
                "Kolom Penjualan tidak dikenal: " + ", ".join(unknown)
            )
        return dict(data)

    @classmethod
    def _coerce_id(cls, record_id: Any) -> int:
        try:
            return int(record_id)
        except (TypeError, ValueError) as exc:
            raise DatabaseValidationError(
                f"{cls.ID_COLUMN} harus berupa integer."
            ) from exc

    def _list_agens(self) -> list[str]:
        with self._engine.connect() as conn:
            rows = conn.execute(text(
                f"SELECT DISTINCT nama_agen FROM {self._full_table()} "
                f"WHERE nama_agen IS NOT NULL AND nama_agen <> '' "
                f"ORDER BY nama_agen"
            )).fetchall()
        return [str(r[0]) for r in rows]

    def _derive_rows_for_agen(self, agen: str) -> list[dict[str, Any]]:
        """[FOKUS A] Baca dari view kanonik v_ledger_b."""
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(f"""
                    SELECT master_id,
                           batch_id,
                           tanggal,
                           nama_customer,
                           kristal, serut, harga, jumlah,
                           pengiriman,
                           piutang_per_invoice,
                           pembayaran,
                           piutang_berjalan,
                           komisi_nominal,
                           saldo_komisi,
                           komisi_cair
                      FROM {self.SCHEMA}.{self.VIEW}
                     WHERE nama_agen = :agen
                     ORDER BY master_id
                """),
                {"agen": agen},
            ).fetchall()

        out: list[dict[str, Any]] = []
        for r in rows:
            m = dict(r._mapping)
            jumlah = m["jumlah"]
            out.append({
                "penjualan_id":        m["master_id"],
                "master_id":           m["master_id"],
                "batch_id":            m["batch_id"],
                "tanggal":             m["tanggal"],
                "nama_agen":           agen,
                "nama_customer":       m["nama_customer"],
                "kristal":             m["kristal"],
                "serut":               m["serut"],
                "harga":               m["harga"],
                "jumlah":              jumlah,
                "total":               jumlah,
                "pengiriman":          m["pengiriman"],
                "catatan":             None,
                "piutang_per_invoice": m["piutang_per_invoice"],
                "pembayaran":          m["pembayaran"],
                "piutang_berjalan":    m["piutang_berjalan"],
                "komisi_nominal":      m["komisi_nominal"],
                "saldo_komisi":        m["saldo_komisi"],
                "komisi_cair":         m["komisi_cair"],
            })
        return out

    def _invalidate_derivation(self, agen: str) -> None:
        """[FOKUS A] Re-derive agen setelah mutasi staging_master."""
        try:
            from src.services.derive_worker import DeriveWorker
            DeriveWorker(self._engine).derive_agen(agen)
        except Exception as exc:
            _log.warning(
                "derive_agen(%s) pasca mutasi penjualan gagal: %s",
                agen, exc,
            )

    # --------------------------------------------------------------- #
    # Introspection
    # --------------------------------------------------------------- #
    def headers(self) -> list[str]:
        return list(self.PUBLIC_HEADERS)

    def select_worksheet(self, worksheet_name: str) -> None:
        value = str(worksheet_name or "").strip()
        if not value:
            raise DatabaseValidationError("Worksheet penjualan wajib diisi.")
        self.worksheet_name = value

    # --------------------------------------------------------------- #
    # Read
    # --------------------------------------------------------------- #
    def all(self) -> list[dict[str, Any]]:
        if self.worksheet_name:
            return self._derive_rows_for_agen(self.worksheet_name)
        out: list[dict[str, Any]] = []
        for agen in self._list_agens():
            out.extend(self._derive_rows_for_agen(agen))
        return out

    def get_by_id(self, record_id: Any) -> dict[str, Any]:
        rid = self._coerce_id(record_id)
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    f"SELECT master_id, nama_agen FROM {self._full_table()} "
                    f"WHERE master_id = :rid"
                ),
                {"rid": rid},
            ).fetchone()
        if row is None:
            raise DatabaseValidationError(
                f"Baris penjualan {self.ID_COLUMN}={rid} tidak ditemukan."
            )
        agen = str(row.nama_agen or "")
        if not agen:
            raise DatabaseValidationError(
                f"Baris penjualan {self.ID_COLUMN}={rid} tidak memiliki agen."
            )
        for r in self._derive_rows_for_agen(agen):
            if r["penjualan_id"] == rid:
                return r
        raise DatabaseValidationError(
            f"Baris penjualan {self.ID_COLUMN}={rid} tidak ditemukan (derived)."
        )

    def get_by_date(self, date: str) -> list[dict[str, Any]]:
        target = str(date or "").strip()
        if not target:
            raise DatabaseValidationError(f"{self.DATE_COLUMN} wajib diisi.")
        out: list[dict[str, Any]] = []
        for agen in self._list_agens():
            for row in self._derive_rows_for_agen(agen):
                if str(row.get("tanggal") or "") == target:
                    out.append(row)
        return out

    def get_by_customer(self, agen: str) -> list[dict[str, Any]]:
        target = str(agen or "").strip()
        if not target:
            raise DatabaseValidationError(f"{self.CUSTOMER_COLUMN} wajib diisi.")
        return self._derive_rows_for_agen(target)

    def get_by_product(self, product_column: str) -> list[dict[str, Any]]:
        col = str(product_column or "").strip()
        if col not in self.PRODUCT_COLUMNS:
            raise DatabaseValidationError(
                "Kolom produk tidak dikenal: " + col
            )
        out: list[dict[str, Any]] = []
        for agen in self._list_agens():
            for row in self._derive_rows_for_agen(agen):
                if row.get(col):
                    out.append(row)
        return out

    # --------------------------------------------------------------- #
    # Write
    # --------------------------------------------------------------- #
    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        payload = self._filter_payload(data)
        if not payload:
            raise DatabaseValidationError("Data penjualan kosong.")
        payload.setdefault("create_by", "system")
        payload.setdefault("create_at", datetime.now(timezone.utc))

        columns = list(payload.keys())
        placeholders = ", ".join(f":{c}" for c in columns)
        sql = (
            f"INSERT INTO {self._full_table()} ({', '.join(columns)}) "
            f"VALUES ({placeholders}) RETURNING master_id, nama_agen"
        )
        with self._engine.begin() as conn:
            row = conn.execute(text(sql), payload).fetchone()
        if row is None:
            raise DatabaseValidationError("INSERT penjualan tidak mengembalikan baris.")

        master_id = int(row[0])
        agen = str(row[1] or "")
        if agen:
            self._invalidate_derivation(agen)
        return self.get_by_id(master_id)

    def update(self, record_id: Any, data: dict[str, Any]) -> dict[str, Any]:
        rid = self._coerce_id(record_id)
        payload = self._filter_payload(data)
        if not payload:
            raise DatabaseValidationError("Data penjualan kosong.")
        payload["update_at"] = datetime.now(timezone.utc)
        payload.setdefault("update_by", "system")

        assignments = ", ".join(f"{col} = :{col}" for col in payload)
        sql = (
            f"UPDATE {self._full_table()} SET {assignments} "
            f"WHERE {self.ID_COLUMN} = :_rid "
            f"RETURNING master_id, nama_agen"
        )
        params = {**payload, "_rid": rid}
        with self._engine.begin() as conn:
            row = conn.execute(text(sql), params).fetchone()
        if row is None:
            raise DatabaseValidationError(
                f"Baris penjualan {self.ID_COLUMN}={rid} tidak ditemukan."
            )
        agen = str(row[1] or payload.get("nama_agen") or "")
        if agen:
            self._invalidate_derivation(agen)
        return self.get_by_id(rid)

    def delete(self, record_id: Any) -> int:
        rid = self._coerce_id(record_id)
        with self._engine.begin() as conn:
            row = conn.execute(
                text(
                    f"SELECT nama_agen FROM {self._full_table()} "
                    f"WHERE {self.ID_COLUMN} = :rid"
                ),
                {"rid": rid},
            ).fetchone()
            if row is None:
                raise DatabaseValidationError(
                    f"Baris penjualan {self.ID_COLUMN}={rid} tidak ditemukan."
                )
            agen = str(row[0] or "")
            res = conn.execute(
                text(
                    f"DELETE FROM {self._full_table()} "
                    f"WHERE {self.ID_COLUMN} = :rid"
                ),
                {"rid": rid},
            )
        if agen:
            self._invalidate_derivation(agen)
        return int(res.rowcount or 0)


SalesRepository = PenjualanRepository


__all__ = ["PenjualanRepository", "SalesRepository"]