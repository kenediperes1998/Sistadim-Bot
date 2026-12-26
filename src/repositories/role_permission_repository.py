# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/role_permission_repository.py

from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.database.query import DatabaseQuery
from src.database.repository import GoogleSheetsRepository


class RolePermissionRepository:
    """
    Domain repository untuk worksheet dB_role_permission.

    Tanggung jawab:
    - membaca relasi role-permission
    - mencari permission berdasarkan role
    - mencari role berdasarkan permission
    - membuat relasi role-permission
    - memperbarui relasi role-permission
    - menghapus relasi role-permission

    Repository tidak menangani authorization business rule.
    """

    WORKSHEET_NAME = "dB_role_permission"

    ID_COLUMN = "role_permission_id"
    ROLE_COLUMN = "role_id"
    PERMISSION_COLUMN = "permission_id"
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

    # Masalah: P2-2 (perubahan relasi role-permission tidak
    # meng-invalidate cache RBAC).
    # Perubahan: helper tunggal untuk invalidasi; dipanggil setelah
    # create/update/delete sukses.
    @staticmethod
    def _invalidate_rbac_cache() -> None:
        try:
            from src.cache import get_cache_client
            client = get_cache_client()
            if client.enabled():
                client.invalidate_domain_sync("auth")
        except Exception:
            pass
        try:
            from src.auth.runtime import authorization
            authorization.invalidate()
        except Exception:
            pass

    def headers(self) -> list[str]:
        return self.repository.headers()

    def all(self) -> list[dict[str, Any]]:
        return self.repository.all()

    def get_by_id(
        self,
        role_permission_id: str,
    ) -> dict[str, Any]:
        if not role_permission_id or not str(role_permission_id).strip():
            raise DatabaseValidationError(
                "role_permission_id wajib diisi."
            )

        return self.repository.get_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(role_permission_id).strip(),
        )

    def get_by_role(
        self,
        role_id: str,
    ) -> list[dict[str, Any]]:
        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError(
                "role_id wajib diisi."
            )

        return self.query.find(
            column=self.ROLE_COLUMN,
            value=str(role_id).strip(),
        )

    def get_by_permission(
        self,
        permission_id: str,
    ) -> list[dict[str, Any]]:
        if not permission_id or not str(permission_id).strip():
            raise DatabaseValidationError(
                "permission_id wajib diisi."
            )

        return self.query.find(
            column=self.PERMISSION_COLUMN,
            value=str(permission_id).strip(),
        )

    def get_by_role_permission(
        self,
        role_id: str,
        permission_id: str,
    ) -> list[dict[str, Any]]:
        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError(
                "role_id wajib diisi."
            )

        if not permission_id or not str(permission_id).strip():
            raise DatabaseValidationError(
                "permission_id wajib diisi."
            )

        return self.query.where(
            {
                self.ROLE_COLUMN: str(role_id).strip(),
                self.PERMISSION_COLUMN: str(permission_id).strip(),
            }
        )

    def get_by_status(
        self,
        status: str = "AKTIF",
    ) -> list[dict[str, Any]]:
        if not status or not str(status).strip():
            raise DatabaseValidationError(
                "status wajib diisi."
            )

        return self.query.find(
            column=self.STATUS_COLUMN,
            value=str(status).strip(),
        )

    def active(self) -> list[dict[str, Any]]:
        return self.query.active()

    def inactive(self) -> list[dict[str, Any]]:
        return self.query.inactive()

    def exists_role_permission(
        self,
        role_id: str,
        permission_id: str,
    ) -> bool:
        return bool(
            self.get_by_role_permission(
                role_id=role_id,
                permission_id=permission_id,
            )
        )

    def create(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data role-permission harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data role-permission tidak boleh kosong."
            )

        result = self.repository.insert(data)
        self._invalidate_rbac_cache()
        return result

    def update(
        self,
        role_permission_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        if not role_permission_id or not str(role_permission_id).strip():
            raise DatabaseValidationError(
                "role_permission_id wajib diisi."
            )

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data update harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data update role-permission tidak boleh kosong."
            )

        result = self.repository.update_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(role_permission_id).strip(),
            data=data,
        )
        self._invalidate_rbac_cache()
        return result

    def delete(
        self,
        role_permission_id: str,
    ) -> None:
        if not role_permission_id or not str(role_permission_id).strip():
            raise DatabaseValidationError(
                "role_permission_id wajib diisi."
            )

        self.repository.delete_by_id(
            id_column=self.ID_COLUMN,
            record_id=str(role_permission_id).strip(),
        )
        self._invalidate_rbac_cache()