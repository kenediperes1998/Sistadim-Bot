# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/user_repository.py

from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.database.query import DatabaseQuery
from src.database.repository import GoogleSheetsRepository


class UserRepository:
    """
    Domain repository untuk worksheet dB_users.

    Tanggung jawab:
    - akses data user
    - pencarian user
    - operasi CRUD user

    Tidak bertanggung jawab atas:
    - authentication
    - password verification
    - authorization
    - permission
    - business workflow
    """

    WORKSHEET_NAME = "dB_users"

    ID_COLUMN = "user_id"
    USERNAME_COLUMN = "username"
    WHATSAPP_COLUMN = "nomor_whatsapp"
    ROLE_COLUMN = "role_id"
    STATUS_COLUMN = "status"

    def __init__(
        self,
        repository: GoogleSheetsRepository | None = None,
        query: DatabaseQuery | None = None,
    ):
        if repository is not None:
            self.repository = repository
        else:
            self.repository = GoogleSheetsRepository(
                self.WORKSHEET_NAME
            )

        if query is not None:
            self.query = query
        else:
            self.query = DatabaseQuery(
                self.WORKSHEET_NAME
            )

    def headers(self) -> list[str]:
        """Mengambil header worksheet."""

        return self.repository.headers()

    def all(self) -> list[dict[str, Any]]:
        """Mengambil seluruh user."""

        return self.repository.all()

    def get_by_id(
        self,
        user_id: str,
    ) -> dict[str, Any]:
        """Mengambil user berdasarkan user_id."""

        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError(
                "user_id wajib diisi."
            )

        return self.repository.get_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(user_id).strip(),
        )

    def get_by_username(
        self,
        username: str,
    ) -> dict[str, Any] | None:
        """Mengambil user berdasarkan username."""

        if not username or not str(username).strip():
            raise DatabaseValidationError(
                "username wajib diisi."
            )

        return self.query.find_first(
            column=self.USERNAME_COLUMN,
            value=str(username).strip(),
        )

    def get_by_whatsapp(
        self,
        nomor_whatsapp: str,
    ) -> dict[str, Any] | None:
        """Mengambil user berdasarkan nomor WhatsApp."""

        if (
            not nomor_whatsapp
            or not str(nomor_whatsapp).strip()
        ):
            raise DatabaseValidationError(
                "nomor_whatsapp wajib diisi."
            )

        from src.core.phone import normalize_whatsapp_phone

        target = normalize_whatsapp_phone(nomor_whatsapp)
        if not target:
            return None

        # Coba exact lookup di gateway terlebih dahulu. Ini mencegah setiap
        # webhook mengunduh seluruh worksheet dB_users hanya untuk identitas.
        candidates = self.repository.find({self.WHATSAPP_COLUMN: target})
        for user in candidates:
            if normalize_whatsapp_phone(user.get(self.WHATSAPP_COLUMN)) == target:
                return user

        # Jika Apps Script mengembalikan representasi angka yang tidak cocok
        # dengan exact filter, fallback ke pencarian terkontrol. Fallback tetap
        # berada di repository sehingga transport dan source A tetap konsisten.
        for user in self.repository.all():
            if normalize_whatsapp_phone(user.get(self.WHATSAPP_COLUMN)) == target:
                return user
        return None

    def get_by_role(
        self,
        role_id: str,
    ) -> list[dict[str, Any]]:
        """Mengambil user berdasarkan role_id."""

        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError(
                "role_id wajib diisi."
            )

        return self.query.find(
            column=self.ROLE_COLUMN,
            value=str(role_id).strip(),
        )

    def get_by_status(
        self,
        status: str = "AKTIF",
    ) -> list[dict[str, Any]]:
        """Mengambil user berdasarkan status."""

        if not status or not str(status).strip():
            raise DatabaseValidationError(
                "status wajib diisi."
            )

        return self.query.find(
            column=self.STATUS_COLUMN,
            value=str(status).strip(),
        )

    def exists_by_username(
        self,
        username: str,
    ) -> bool:
        """Memeriksa apakah username sudah ada."""

        if not username or not str(username).strip():
            raise DatabaseValidationError(
                "username wajib diisi."
            )

        return self.query.exists(
            column=self.USERNAME_COLUMN,
            value=str(username).strip(),
        )

    def exists_by_whatsapp(
        self,
        nomor_whatsapp: str,
    ) -> bool:
        """Memeriksa apakah nomor WhatsApp sudah ada."""

        if (
            not nomor_whatsapp
            or not str(nomor_whatsapp).strip()
        ):
            raise DatabaseValidationError(
                "nomor_whatsapp wajib diisi."
            )

        return self.query.exists(
            column=self.WHATSAPP_COLUMN,
            value=str(nomor_whatsapp).strip(),
        )

    def create(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Membuat user baru."""

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data user harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data user tidak boleh kosong."
            )

        return self.repository.insert(data)

    def update(
        self,
        user_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Memperbarui user."""

        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError(
                "user_id wajib diisi."
            )

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data update harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data update user tidak boleh kosong."
            )

        return self.repository.update_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(user_id).strip(),
            data=data,
        )

    def delete(
        self,
        user_id: str,
    ) -> None:
        """Menghapus user."""

        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError(
                "user_id wajib diisi."
            )

        self.repository.delete_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(user_id).strip(),
        )