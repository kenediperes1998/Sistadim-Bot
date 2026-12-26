# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/user_role_repository.py


from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.database.query import DatabaseQuery
from src.database.repository import GoogleSheetsRepository


class UserRoleRepository:
    """
    Domain repository untuk worksheet dB_user_role.

    Tanggung jawab:
    - membaca relasi user-role
    - mencari relasi user-role
    - membuat relasi user-role
    - memperbarui relasi user-role
    - menghapus relasi user-role

    Repository tidak menangani authorization atau
    permission business rule.
    """

    WORKSHEET_NAME = "dB_user_role"

    ID_COLUMN = "user_role_id"
    USER_COLUMN = "user_id"
    ROLE_COLUMN = "role_id"
    PRIMARY_COLUMN = "is_primary"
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
        """Mengambil header worksheet user-role."""

        return self.repository.headers()

    def all(self) -> list[dict[str, Any]]:
        """Mengambil seluruh relasi user-role."""

        return self.repository.all()

    def get_by_id(
        self,
        user_role_id: str,
    ) -> dict[str, Any]:
        """Mengambil relasi berdasarkan user_role_id."""

        if not user_role_id or not str(user_role_id).strip():
            raise DatabaseValidationError(
                "user_role_id wajib diisi."
            )

        return self.repository.get_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(user_role_id).strip(),
        )

    def get_by_user(
        self,
        user_id: str,
    ) -> list[dict[str, Any]]:
        """Mengambil seluruh role milik user."""

        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError(
                "user_id wajib diisi."
            )

        return self.query.find(
            column=self.USER_COLUMN,
            value=str(user_id).strip(),
        )

    def get_by_role(
        self,
        role_id: str,
    ) -> list[dict[str, Any]]:
        """Mengambil seluruh user pada role."""

        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError(
                "role_id wajib diisi."
            )

        return self.query.find(
            column=self.ROLE_COLUMN,
            value=str(role_id).strip(),
        )

    def get_by_user_role(
        self,
        user_id: str,
        role_id: str,
    ) -> list[dict[str, Any]]:
        """Mengambil relasi berdasarkan user_id dan role_id."""

        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError(
                "user_id wajib diisi."
            )

        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError(
                "role_id wajib diisi."
            )

        return self.query.where(
            {
                self.USER_COLUMN: str(user_id).strip(),
                self.ROLE_COLUMN: str(role_id).strip(),
            }
        )

    def get_by_status(
        self,
        status: str = "AKTIF",
    ) -> list[dict[str, Any]]:
        """Mengambil relasi berdasarkan status."""

        if not status or not str(status).strip():
            raise DatabaseValidationError(
                "status wajib diisi."
            )

        return self.query.find(
            column=self.STATUS_COLUMN,
            value=str(status).strip(),
        )

    def get_primary_by_user(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        """Mengambil primary role user."""

        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError(
                "user_id wajib diisi."
            )

        results = self.query.where(
            {
                self.USER_COLUMN: str(user_id).strip(),
                self.PRIMARY_COLUMN: True,
                self.STATUS_COLUMN: "AKTIF",
            }
        )

        if results:
            return results[0]

        results = self.query.where(
            {
                self.USER_COLUMN: str(user_id).strip(),
                self.PRIMARY_COLUMN: "TRUE",
                self.STATUS_COLUMN: "AKTIF",
            }
        )

        return results[0] if results else None

    def exists_user_role(
        self,
        user_id: str,
        role_id: str,
    ) -> bool:
        """Memeriksa apakah relasi user-role sudah ada."""

        return bool(
            self.get_by_user_role(
                user_id=user_id,
                role_id=role_id,
            )
        )

    def create(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Membuat relasi user-role."""

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data user-role harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data user-role tidak boleh kosong."
            )

        return self.repository.insert(data)

    def update(
        self,
        user_role_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Memperbarui relasi user-role."""

        if not user_role_id or not str(user_role_id).strip():
            raise DatabaseValidationError(
                "user_role_id wajib diisi."
            )

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data update harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data update user-role tidak boleh kosong."
            )

        return self.repository.update_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(user_role_id).strip(),
            data=data,
        )

    def delete(
        self,
        user_role_id: str,
    ) -> None:
        """Menghapus relasi user-role."""

        if not user_role_id or not str(user_role_id).strip():
            raise DatabaseValidationError(
                "user_role_id wajib diisi."
            )

        self.repository.delete_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(user_role_id).strip(),
        )