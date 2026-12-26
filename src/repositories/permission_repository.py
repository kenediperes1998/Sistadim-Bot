# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/permission_repository.py

from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.database.query import DatabaseQuery
from src.database.repository import GoogleSheetsRepository


class PermissionRepository:
    """
    Domain repository untuk worksheet dB_permission.

    Tanggung jawab:
    - membaca data permission
    - mencari permission
    - membuat permission
    - memperbarui permission
    - menghapus permission

    Repository tidak menangani authorization atau
    permission business rule.
    """

    WORKSHEET_NAME = "dB_permission"

    ID_COLUMN = "permission_id"
    MODULE_COLUMN = "module"
    ACTION_COLUMN = "action"
    CODE_COLUMN = "permission_code"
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
        """Mengambil header worksheet permission."""

        return self.repository.headers()

    def all(self) -> list[dict[str, Any]]:
        """Mengambil seluruh permission."""

        return self.repository.all()

    def get_by_id(
        self,
        permission_id: str,
    ) -> dict[str, Any]:
        """Mengambil permission berdasarkan permission_id."""

        if not permission_id or not str(permission_id).strip():
            raise DatabaseValidationError(
                "permission_id wajib diisi."
            )

        return self.repository.get_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(permission_id).strip(),
        )

    def get_by_code(
        self,
        permission_code: str,
    ) -> dict[str, Any] | None:
        """Mengambil permission berdasarkan permission_code."""

        if not permission_code or not str(permission_code).strip():
            raise DatabaseValidationError(
                "permission_code wajib diisi."
            )

        return self.query.find_first(
            column=self.CODE_COLUMN,
            value=str(permission_code).strip(),
        )

    def get_by_module(
        self,
        module: str,
    ) -> list[dict[str, Any]]:
        """Mengambil permission berdasarkan module."""

        if not module or not str(module).strip():
            raise DatabaseValidationError(
                "module wajib diisi."
            )

        return self.query.find(
            column=self.MODULE_COLUMN,
            value=str(module).strip(),
        )

    def get_by_action(
        self,
        action: str,
    ) -> list[dict[str, Any]]:
        """Mengambil permission berdasarkan action."""

        if not action or not str(action).strip():
            raise DatabaseValidationError(
                "action wajib diisi."
            )

        return self.query.find(
            column=self.ACTION_COLUMN,
            value=str(action).strip(),
        )

    def get_by_status(
        self,
        status: str = "AKTIF",
    ) -> list[dict[str, Any]]:
        """Mengambil permission berdasarkan status."""

        if not status or not str(status).strip():
            raise DatabaseValidationError(
                "status wajib diisi."
            )

        return self.query.find(
            column=self.STATUS_COLUMN,
            value=str(status).strip(),
        )

    def active(self) -> list[dict[str, Any]]:
        """Mengambil seluruh permission aktif."""

        return self.query.active()

    def inactive(self) -> list[dict[str, Any]]:
        """Mengambil seluruh permission nonaktif."""

        return self.query.inactive()

    def exists_by_code(
        self,
        permission_code: str,
    ) -> bool:
        """Memeriksa apakah permission_code sudah ada."""

        if not permission_code or not str(permission_code).strip():
            raise DatabaseValidationError(
                "permission_code wajib diisi."
            )

        return self.query.exists(
            column=self.CODE_COLUMN,
            value=str(permission_code).strip(),
        )

    def create(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Membuat permission baru."""

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data permission harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data permission tidak boleh kosong."
            )

        return self.repository.insert(data)

    def update(
        self,
        permission_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Memperbarui permission."""

        if not permission_id or not str(permission_id).strip():
            raise DatabaseValidationError(
                "permission_id wajib diisi."
            )

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data update harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data update permission tidak boleh kosong."
            )

        return self.repository.update_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(permission_id).strip(),
            data=data,
        )

    def delete(
        self,
        permission_id: str,
    ) -> None:
        """Menghapus permission."""

        if not permission_id or not str(permission_id).strip():
            raise DatabaseValidationError(
                "permission_id wajib diisi."
            )

        self.repository.delete_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(permission_id).strip(),
        )