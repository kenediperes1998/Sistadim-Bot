# /home/nitesane98/Documents/Sistadim-ERP/src/services/penjualan_service.py
from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.repositories.penjualan_repository import PenjualanRepository
from src.validators.penjualan_validator import PenjualanValidator


# [FIX A.3-03] Field routing-only yang dibuang dari payload sebelum
# diteruskan ke repository. `agen` dipertahankan sebagai ALIAS yang
# dinormalkan ke `nama_agen` (kolom fisik), bukan kolom terpisah.
_ROUTING_ONLY_FIELDS: frozenset[str] = frozenset({
    "worksheet_name",
    "sheet_name",
})


class PenjualanService:
    """Business logic domain penjualan -> tabel transaksi.penjualan."""

    def __init__(
        self,
        repository=None,
        validator=PenjualanValidator,
        worksheet_name=None,
    ):
        self.repository = repository or PenjualanRepository(
            worksheet_name=worksheet_name
        )
        self.validator = validator

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _strip_routing(data: dict[str, Any]) -> dict[str, Any]:
        """[FIX A.3-03] Buang field routing-only; normalkan alias `agen`.

        - `worksheet_name` / `sheet_name` dibuang (murni routing).
        - `agen` adalah ALIAS untuk `nama_agen`; dinormalkan agar tidak
          pernah sampai ke repository sebagai kolom terpisah.
        """
        if not isinstance(data, dict):
            return {}
        payload = {k: v for k, v in data.items() if k not in _ROUTING_ONLY_FIELDS}
        if "agen" in payload and "nama_agen" not in payload:
            payload["nama_agen"] = payload.pop("agen")
        return payload

    # ------------------------------------------------------------------ #
    # Read
    # ------------------------------------------------------------------ #
    def list(self):
        return self.repository.all()

    def get(self, transaction_id):
        return self.repository.get_by_id(transaction_id)

    def by_date(self, date):
        return self.repository.get_by_date(date)

    def by_customer(self, customer_id):
        return self.repository.get_by_customer(customer_id)

    def by_product(self, product_id):
        return self.repository.get_by_product(product_id)

    # ------------------------------------------------------------------ #
    # Write
    # ------------------------------------------------------------------ #
    def create(self, data: dict[str, Any]):
        if not isinstance(data, dict) or not data:
            raise DatabaseValidationError("Data penjualan tidak boleh kosong.")

        payload = self._strip_routing(data)

        if not self.repository.worksheet_name and not str(payload.get("nama_agen") or "").strip():
            raise DatabaseValidationError("worksheet_name/nama_agen wajib diisi.")
        if not str(payload.get("jumlah") or "").strip() and payload.get("jumlah") != 0:
            raise DatabaseValidationError("jumlah penjualan wajib diisi.")

        # [FIX A.3-03] Validator dijalankan setelah normalisasi alias.
        self.validator.validate(payload, require_id=False)

        return self.repository.create(payload)

    def update(self, transaction_id, data):
        if not transaction_id:
            raise DatabaseValidationError("record_id wajib diisi.")
        if not isinstance(data, dict) or not data:
            raise DatabaseValidationError(
                "Data update penjualan tidak boleh kosong."
            )

        payload = self._strip_routing(data)
        self.validator.validate(payload, require_id=False)

        return self.repository.update(transaction_id, payload)

    def delete(self, transaction_id):
        return self.repository.delete(transaction_id)


__all__ = ["PenjualanService"]