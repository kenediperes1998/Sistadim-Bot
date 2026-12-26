# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/reject_repository.py
from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.repositories.postgresql_crud import PostgreSQLCrud
from src.adapters.spreadsheet_c.operasional import CReturnAdapter


class RejectRepository:
    """Repository reject — read via CReturnAdapter, write via PostgreSQLCrud.

    [A.3] Sebelumnya `create`/`update`/`delete` seluruhnya raise ValueError
    sehingga Menu Operasional opsi 5 (Reject) tidak dapat menulis.
    Sekarang write dialihkan ke `PostgreSQLCrud` entity `riject`
    (schema `operasional.riject`) — satu jalur dengan CRUD generik lain.
    Read tetap lewat `CReturnAdapter` supaya laporan riject tetap
    tersedia tanpa perubahan kontrak.
    """

    WORKSHEET_NAME = None
    ID_COLUMN = "_row_id"
    ENTITY = "riject"

    def __init__(self, repository=None, query=None, adapter=None, crud=None):
        self.adapter = adapter or CReturnAdapter()
        self._crud = crud or PostgreSQLCrud()

    # ------------------------------------------------------------------
    # READ
    # ------------------------------------------------------------------
    def headers(self) -> list[str]:
        try:
            schema, table, _id = self._crud.table_of(self.ENTITY)
            return list(self._crud._exposed_columns(schema, table))
        except Exception:
            return []

    def all(self) -> list[dict[str, Any]]:
        return self._crud.read_all(self.ENTITY)

    def get_by_id(self, reject_id) -> dict[str, Any]:
        if not str(reject_id or "").strip():
            raise DatabaseValidationError("reject_id wajib diisi.")
        row = self._crud.read_one(self.ENTITY, reject_id)
        if row is None:
            raise KeyError(f"Reject {reject_id} tidak ditemukan.")
        return row

    def get_by_production(self, production_id):
        return []

    def get_by_product(self, product_id):
        return []

    # ------------------------------------------------------------------
    # WRITE — via PostgreSQLCrud (operasional.riject)
    # ------------------------------------------------------------------
    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict) or not data:
            raise DatabaseValidationError("Data reject tidak boleh kosong.")
        return self._crud.create(self.ENTITY, data)

    def update(self, reject_id, data: dict[str, Any]) -> dict[str, Any]:
        if not str(reject_id or "").strip():
            raise DatabaseValidationError("reject_id wajib diisi.")
        if not isinstance(data, dict) or not data:
            raise DatabaseValidationError("Data reject tidak boleh kosong.")
        result = self._crud.update(self.ENTITY, reject_id, data)
        if result is None:
            raise DatabaseValidationError(
                f"Reject {reject_id} tidak ditemukan."
            )
        return result

    def delete(self, reject_id) -> int:
        if not str(reject_id or "").strip():
            raise DatabaseValidationError("reject_id wajib diisi.")
        count = self._crud.delete(self.ENTITY, reject_id)
        if count == 0:
            raise DatabaseValidationError(
                f"Reject {reject_id} tidak ditemukan."
            )
        return count