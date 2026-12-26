# /home/nitesane98/Documents/Sistadim-ERP/src/services/role_service.py
from __future__ import annotations

from typing import Any

from src.database.exceptions import (
    DatabaseValidationError,
    DuplicateRecordError,
)
from src.repositories.role_repository import RoleRepository


class RoleService:
    """
    Business service untuk pengelolaan role.

    Service bertanggung jawab atas business rule role,
    sedangkan operasi Google Sheets tetap ditangani repository.
    """

    def __init__(self, role_repository=None):
        self._repository = role_repository

    @property
    def repository(self):
        if self._repository is None:
            self._repository = RoleRepository()
        return self._repository

    @repository.setter
    def repository(self, value):
        self._repository = value

    # ------------------------------------------------------------------ #
    # Read
    # ------------------------------------------------------------------ #

    def list_roles(self) -> list[dict[str, Any]]:
        return self.repository.all()

    def list_active_roles(self) -> list[dict[str, Any]]:
        return self.repository.active()

    def get_role(self, role_id: str) -> dict[str, Any]:
        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError("role_id wajib diisi.")
        return self.repository.get_by_id(role_id)

    def get_role_by_code(
        self, role_code: str
    ) -> dict[str, Any] | None:
        if not role_code or not str(role_code).strip():
            raise DatabaseValidationError(
                "role_code wajib diisi."
            )
        return self.repository.get_by_code(role_code)

    def has_role_code(self, role_code: str) -> bool:
        if not role_code or not str(role_code).strip():
            raise DatabaseValidationError(
                "role_code wajib diisi."
            )
        return self.repository.get_by_code(role_code) is not None

    # ------------------------------------------------------------------ #
    # Write
    # ------------------------------------------------------------------ #

    # Masalah: P2-1 (update role tidak invalidate cache RBAC).
    # Perubahan: panggil _invalidate_rbac_cache() setelah setiap
    # mutasi sukses. Cache RBAC berada di namespace "auth" pada
    # RedisIdentityCache/Authorization.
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

    def create_role(self, data: dict[str, Any]) -> dict[str, Any]:
        self._validate_role_data(data, require_id=True)

        role_code = str(data.get("role_code", "")).strip()
        if self.repository.get_by_code(role_code) is not None:
            raise DuplicateRecordError(
                f"role_code '{role_code}' sudah digunakan."
            )

        result = self.repository.create(data)
        self._invalidate_rbac_cache()
        return result

    def update_role(
        self,
        role_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError("role_id wajib diisi.")

        if not isinstance(data, dict) or not data:
            raise DatabaseValidationError(
                "Data role tidak boleh kosong."
            )

        self._validate_role_data(data, require_id=False)

        role_code = data.get("role_code")
        if role_code is not None:
            role_code = str(role_code).strip()
            existing = self.repository.get_by_code(role_code)
            if (
                existing is not None
                and str(existing.get("role_id", ""))
                != str(role_id)
            ):
                raise DuplicateRecordError(
                    f"role_code '{role_code}' sudah digunakan."
                )

        result = self.repository.update(
            role_id=role_id, data=data
        )
        self._invalidate_rbac_cache()
        return result

    def delete_role(self, role_id: str) -> None:
        if not role_id or not str(role_id).strip():
            raise DatabaseValidationError("role_id wajib diisi.")
        self.repository.delete(role_id)
        self._invalidate_rbac_cache()

    # ------------------------------------------------------------------ #
    # Validation
    # ------------------------------------------------------------------ #

    @staticmethod
    def _validate_role_data(
        data: dict[str, Any],
        require_id: bool = True,
    ) -> None:
        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data role harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data role tidak boleh kosong."
            )

        if require_id:
            role_id = str(data.get("role_id", "")).strip()
            if not role_id:
                raise DatabaseValidationError(
                    "role_id wajib diisi."
                )

        for field in ("role_code", "role_name"):
            value = str(data.get(field, "")).strip()
            if not value:
                raise DatabaseValidationError(
                    f"{field} wajib diisi."
                )

        status = str(data.get("status", "")).strip()
        if status and status.upper() not in {
            "AKTIF",
            "NONAKTIF",
        }:
            raise DatabaseValidationError(
                "status role harus AKTIF atau NONAKTIF."
            )