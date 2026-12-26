# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/user_scope_repository.py

from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.database.query import DatabaseQuery
from src.database.repository import GoogleSheetsRepository


class UserScopeRepository:
    """
    Domain repository untuk worksheet dB_user_scope.

    Tanggung jawab:
    - membaca scope user
    - mencari scope user
    - membuat scope user
    - memperbarui scope user
    - menghapus scope user

    Repository tidak menangani authorization atau
    permission business rule.
    """

    WORKSHEET_NAME = "dB_user_scope"

    ID_COLUMN = "scope_id"
    USER_COLUMN = "user_id"
    TYPE_COLUMN = "scope_type"
    KEY_COLUMN = "scope_key"
    VALUE_COLUMN = "scope_value"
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
        """Mengambil header worksheet user scope."""

        return self.repository.headers()

    def all(self) -> list[dict[str, Any]]:
        """Mengambil seluruh scope user."""

        return self.repository.all()

    def get_by_id(
        self,
        scope_id: str,
    ) -> dict[str, Any]:
        """Mengambil scope berdasarkan scope_id."""

        if not scope_id or not str(scope_id).strip():
            raise DatabaseValidationError(
                "scope_id wajib diisi."
            )

        return self.repository.get_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(scope_id).strip(),
        )

    def get_by_user(
        self,
        user_id: str,
    ) -> list[dict[str, Any]]:
        """Mengambil seluruh scope milik user."""

        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError(
                "user_id wajib diisi."
            )

        return self.query.find(
            column=self.USER_COLUMN,
            value=str(user_id).strip(),
        )

    def get_by_scope_type(
        self,
        scope_type: str,
    ) -> list[dict[str, Any]]:
        """Mengambil scope berdasarkan scope_type."""

        if not scope_type or not str(scope_type).strip():
            raise DatabaseValidationError(
                "scope_type wajib diisi."
            )

        return self.query.find(
            column=self.TYPE_COLUMN,
            value=str(scope_type).strip(),
        )

    def get_by_scope_key(
        self,
        scope_key: str,
    ) -> list[dict[str, Any]]:
        """Mengambil scope berdasarkan scope_key."""

        if not scope_key or not str(scope_key).strip():
            raise DatabaseValidationError(
                "scope_key wajib diisi."
            )

        return self.query.find(
            column=self.KEY_COLUMN,
            value=str(scope_key).strip(),
        )

    def get_by_user_scope(
        self,
        user_id: str,
        scope_key: str,
        scope_value: str,
    ) -> list[dict[str, Any]]:
        """Mengambil scope berdasarkan user, key, dan value."""

        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError(
                "user_id wajib diisi."
            )

        if not scope_key or not str(scope_key).strip():
            raise DatabaseValidationError(
                "scope_key wajib diisi."
            )

        if not scope_value or not str(scope_value).strip():
            raise DatabaseValidationError(
                "scope_value wajib diisi."
            )

        return self.query.where(
            {
                self.USER_COLUMN: str(user_id).strip(),
                self.KEY_COLUMN: str(scope_key).strip(),
                self.VALUE_COLUMN: str(scope_value).strip(),
            }
        )

    def get_by_status(
        self,
        status: str = "AKTIF",
    ) -> list[dict[str, Any]]:
        """Mengambil scope berdasarkan status."""

        if not status or not str(status).strip():
            raise DatabaseValidationError(
                "status wajib diisi."
            )

        return self.query.find(
            column=self.STATUS_COLUMN,
            value=str(status).strip(),
        )

    def active(self) -> list[dict[str, Any]]:
        """Mengambil seluruh scope aktif."""

        return self.query.active()

    def inactive(self) -> list[dict[str, Any]]:
        """Mengambil seluruh scope nonaktif."""

        return self.query.inactive()

    def exists_user_scope(
        self,
        user_id: str,
        scope_key: str,
        scope_value: str,
    ) -> bool:
        """Memeriksa apakah scope user sudah ada."""

        return bool(
            self.get_by_user_scope(
                user_id=user_id,
                scope_key=scope_key,
                scope_value=scope_value,
            )
        )

    def create(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Membuat scope user baru."""

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data user scope harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data user scope tidak boleh kosong."
            )

        return self.repository.insert(data)

    def update(
        self,
        scope_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Memperbarui scope user."""

        if not scope_id or not str(scope_id).strip():
            raise DatabaseValidationError(
                "scope_id wajib diisi."
            )

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data update harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data update user scope tidak boleh kosong."
            )

        return self.repository.update_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(scope_id).strip(),
            data=data,
        )

    def delete(
        self,
        scope_id: str,
    ) -> None:
        """Menghapus scope user."""

        if not scope_id or not str(scope_id).strip():
            raise DatabaseValidationError(
                "scope_id wajib diisi."
            )

        self.repository.delete_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(scope_id).strip(),
        )