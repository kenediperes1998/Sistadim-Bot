# /home/nitesane98/Documents/Sistadim-ERP/src/validators/produk_validator.py
"""[FIX-AUDIT-12] Header komentar disesuaikan dengan nama file aktual
(`produk_validator.py`, bukan `product_validator.py`)."""
from __future__ import annotations
from typing import Any
from src.database.exceptions import DatabaseValidationError


class ProductValidator:
    """Validator reusable untuk data product."""

    @staticmethod
    def validate(data: dict[str, Any], require_id: bool = True) -> None:
        if not isinstance(data, dict):
            raise DatabaseValidationError("Data product harus berupa dictionary.")
        if not data:
            raise DatabaseValidationError("Data product tidak boleh kosong.")
        if require_id:
            product_id = str(data.get("product_id", "")).strip()
            if not product_id:
                raise DatabaseValidationError("product_id wajib diisi.")