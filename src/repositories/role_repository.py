# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/role_repository.py

from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.database.query import DatabaseQuery
from src.database.repository import GoogleSheetsRepository


class RoleRepository:
    """
    Domain repository untuk worksheet dB_role.

    Tanggung jawab:
    - membaca data role
    - mencari role
    - membuat role
    - memperbarui role
    - menghapus role

    Repository tidak menangani authorization atau
    permission business rule.
    """

    WORKSHEET_NAME = "dB_role"

    ID_COLUMN = "role_id"
    CODE_COLUMN = "role_code"
    NAME_COLUMN = "role_name"
    STATUS_COLUMN = "status"

    def __init__(
        self,
        repository: GoogleSheetsRepository | None = None,
        query: DatabaseQuery | None = None,
    ):
        self.repository = repository or GoogleSheetsRepository(
            self.WORKSHEET_NAME
        )
        self.query = query or DatabaseQuery(
            self.WORKSHEET_NAME
        )

    def headers(self) -> list[str]:
        """Mengambil header worksheet role."""
        return self.repository.headers()

    def all(self) -> list[dict[str, Any]]:
        """Mengambil seluruh role (termasuk nonaktif)."""
        return self.repository.all()

    def get_by_id(self, role_id: str) -> dict[str, Any]:
        """Mengambil role berdasarkan role_id."""
        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError("role_id wajib diisi.")
        return self.repository.get_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(role_id).strip(),
        )

    def get_by_code(self, role_code: str) -> dict[str, Any] | None:
        """Mengambil role berdasarkan role_code."""
        if not role_code or not str(role_code).strip():
            raise DatabaseValidationError("role_code wajib diisi.")
        return self.query.find_first(
            column=self.CODE_COLUMN,
            value=str(role_code).strip(),
        )

    def get_by_name(self, role_name: str) -> dict[str, Any] | None:
        """Mengambil role berdasarkan role_name."""
        if not role_name or not str(role_name).strip():
            raise DatabaseValidationError("role_name wajib diisi.")
        return self.query.find_first(
            column=self.NAME_COLUMN,
            value=str(role_name).strip(),
        )

    def get_by_status(self, status: str = "AKTIF") -> list[dict[str, Any]]:
        """Mengambil role berdasarkan status."""
        if not status or not str(status).strip():
            raise DatabaseValidationError("status wajib diisi.")
        return self.query.find(
            column=self.STATUS_COLUMN,
            value=str(status).strip(),
        )

    def active(self) -> list[dict[str, Any]]:
        """Mengambil seluruh role aktif."""
        # Gunakan get_by_status agar konsisten
        return self.get_by_status("AKTIF")

    def inactive(self) -> list[dict[str, Any]]:
        """Mengambil seluruh role nonaktif."""
        return self.get_by_status("NONAKTIF")  # asumsikan status nonaktif

    def exists_by_code(self, role_code: str) -> bool:
        """Memeriksa apakah role_code sudah ada."""
        if not role_code or not str(role_code).strip():
            raise DatabaseValidationError("role_code wajib diisi.")
        return self.query.exists(
            column=self.CODE_COLUMN,
            value=str(role_code).strip(),
        )

    def exists_by_name(self, role_name: str) -> bool:
        """Memeriksa apakah role_name sudah ada."""
        if not role_name or not str(role_name).strip():
            raise DatabaseValidationError("role_name wajib diisi.")
        return self.query.exists(
            column=self.NAME_COLUMN,
            value=str(role_name).strip(),
        )

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        """Membuat role baru."""
        if not isinstance(data, dict):
            raise DatabaseValidationError("Data role harus berupa dictionary.")
        if not data:
            raise DatabaseValidationError("Data role tidak boleh kosong.")
        return self.repository.insert(data)

    def update(self, role_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Memperbarui role."""
        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError("role_id wajib diisi.")
        if not isinstance(data, dict):
            raise DatabaseValidationError("Data update harus berupa dictionary.")
        if not data:
            raise DatabaseValidationError("Data update role tidak boleh kosong.")
        return self.repository.update_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(role_id).strip(),
            data=data,
        )

    def delete(self, role_id: str) -> None:
        """Menghapus role."""
        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError("role_id wajib diisi.")
        self.repository.delete_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(role_id).strip(),
        )