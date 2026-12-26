# /home/nitesane98/Documents/Sistadim-ERP/src/validators/customer_validator.py
from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError


class CustomerValidator:
    """Validator reusable untuk data customer."""

    @staticmethod
    def validate(
        data: dict[str, Any],
        require_id: bool = True,
        require_code: bool = True,
    ) -> None:
        """Memvalidasi struktur dasar data customer."""

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data customer harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data customer tidak boleh kosong."
            )

        if require_id:
            customer_id = str(
                data.get("customer_id", "")
            ).strip()

            if not customer_id:
                raise DatabaseValidationError(
                    "customer_id wajib diisi."
                )

        if require_code:
            customer_code = str(
                data.get("kode_pelanggan", "")
            ).strip()

            if not customer_code:
                raise DatabaseValidationError(
                    "kode_pelanggan wajib diisi."
                )
