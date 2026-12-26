# /home/nitesane98/Documents/Sistadim-ERP/src/validators/penjualan_validator.py
"""Validasi payload penjualan — selaras dengan DDL `transaksi.penjualan`.

[FIX A.3-01] ALLOWED_COLUMNS memakai nama kolom fisik aktual:
    `nama_agen`, `nama_customer`, `pengiriman` — bukan alias fiktif
    `agen`, `sub_agen`.

[FIX A.3-02] Kolom read-only/generated (`penjualan_id`, `master_id`,
    `batch_id`, `total`, `_sync_*`) DILARANG masuk payload tulis.
"""
from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.validators.common import require_dict, require_text


class PenjualanValidator:
    ID_COLUMN = "penjualan_id"
    KEY_COLUMNS = ("tanggal", "nama_agen", "nama_customer")

    ALLOWED_COLUMNS = {
        "tanggal", "nama_agen", "nama_customer",
        "kristal", "serut", "harga", "jumlah",
        "pengiriman", "catatan",
        "create_by", "create_at", "update_by", "update_at",
    }
    READONLY_OR_INTERNAL_COLUMNS = frozenset({
        "penjualan_id", "master_id", "batch_id", "total",
        "_sync_updated_at", "_sync_hash", "_sync_origin",
    })

    @classmethod
    def validate(cls, data: dict[str, Any], require_id: bool = False) -> None:
        require_dict(data, "Data penjualan")

        internal = sorted(k for k in data if k in cls.READONLY_OR_INTERNAL_COLUMNS)
        if internal:
            raise DatabaseValidationError(
                "Kolom read-only/internal tidak boleh ditulis langsung: "
                + ", ".join(internal)
            )

        unknown = [key for key in data if key not in cls.ALLOWED_COLUMNS]
        if unknown:
            raise DatabaseValidationError(
                "Kolom Penjualan tidak dikenal: " + ", ".join(unknown)
            )

        if require_id:
            require_text(data.get(cls.ID_COLUMN), cls.ID_COLUMN)

        if not str(data.get("nama_agen") or "").strip():
            raise DatabaseValidationError("nama_agen wajib diisi.")

        if not str(data.get("tanggal") or "").strip():
            raise DatabaseValidationError("tanggal wajib diisi.")