# /home/nitesane98/Documents/Sistadim-ERP/src/services/permission_service.py

from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError, DuplicateRecordError
from src.repositories.permission_repository import PermissionRepository


class PermissionService:
    """
    Business service untuk pengelolaan permission.

    Service bertanggung jawab atas business rule permission,
    sedangkan operasi Google Sheets tetap ditangani repository.
    """

    def __init__(self, permission_repository=None):
        self._repository = permission_repository

    @property
    def repository(self):
        if self._repository is None:
            self._repository = PermissionRepository()
        return self._repository

    @repository.setter
    def repository(self, value):
        self._repository = value

    # ------------------------------------------------------------------ #
    # Cache invalidation (Masalah: P2-1 — update permission tidak
    # meng-invalidate cache RBAC). Cache RBAC berada di namespace "auth"
    # pada RedisIdentityCache + cache internal Authorization.
    # ------------------------------------------------------------------ #
    @staticmethod
    def _invalidate_rbac_cache() -> None:
        try:
            from src.cache import get_cache_client
            client = get_cache_client()
            if client.enabled():
                client.invalidate_domain_sync("auth")
        except Exception:
            # Invalidasi cache TIDAK boleh menggagalkan operasi bisnis.
            pass
        try:
            from src.auth.runtime import authorization
            authorization.invalidate()
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # Read
    # ------------------------------------------------------------------ #

    def list_permissions(self) -> list[dict[str, Any]]:
        """Mengambil seluruh permission."""
        return self.repository.all()

    def list_active_permissions(self) -> list[dict[str, Any]]:
        """Mengambil permission aktif."""
        return self.repository.get_by_status("AKTIF")

    def list_inactive_permissions(self) -> list[dict[str, Any]]:
        """Mengambil permission nonaktif."""
        return self.repository.get_by_status("NONAKTIF")

    def get_permission(self, permission_id: str) -> dict[str, Any]:
        """Mengambil permission berdasarkan permission_id."""
        if not permission_id or not str(permission_id).strip():
            raise DatabaseValidationError("permission_id wajib diisi.")
        return self.repository.get_by_id(str(permission_id).strip())

    def get_permission_by_code(
        self, permission_code: str
    ) -> dict[str, Any] | None:
        """Mengambil permission berdasarkan permission_code."""
        if not permission_code or not str(permission_code).strip():
            raise DatabaseValidationError("permission_code wajib diisi.")
        return self.repository.get_by_code(str(permission_code).strip())

    def has_permission_code(self, permission_code: str) -> bool:
        """Memeriksa keberadaan permission_code."""
        if not permission_code or not str(permission_code).strip():
            raise DatabaseValidationError("permission_code wajib diisi.")
        return self.repository.get_by_code(str(permission_code).strip()) is not None

    # ------------------------------------------------------------------ #
    # Write
    # ------------------------------------------------------------------ #

    def create_permission(self, data: dict[str, Any]) -> dict[str, Any]:
        """Membuat permission baru."""
        self._validate_permission_data(data, require_id=True)

        permission_code = str(data.get("permission_code", "")).strip()
        if self.repository.get_by_code(permission_code) is not None:
            raise DuplicateRecordError(
                f"permission_code '{permission_code}' sudah digunakan."
            )

        result = self.repository.create(data)
        self._invalidate_rbac_cache()
        return result

    def update_permission(
        self,
        permission_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Memperbarui permission."""
        if not permission_id or not str(permission_id).strip():
            raise DatabaseValidationError("permission_id wajib diisi.")

        if not isinstance(data, dict) or not data:
            raise DatabaseValidationError(
                "Data permission tidak boleh kosong."
            )

        self._validate_permission_data(data, require_id=False)

        permission_code = data.get("permission_code")

        if permission_code is not None:
            permission_code = str(permission_code).strip()

            existing = self.repository.get_by_code(
                permission_code
            )

            if (
                existing is not None
                and str(existing.get("permission_id", ""))
                != str(permission_id)
            ):
                raise DuplicateRecordError(
                    f"permission_code '{permission_code}' sudah digunakan."
                )

        result = self.repository.update(
            permission_id=permission_id,
            data=data,
        )
        self._invalidate_rbac_cache()
        return result

    def delete_permission(
        self,
        permission_id: str,
    ) -> None:
        """Menghapus permission."""

        if not permission_id or not str(permission_id).strip():
            raise DatabaseValidationError(
                "permission_id wajib diisi."
            )

        self.repository.delete(permission_id)
        self._invalidate_rbac_cache()

    # ------------------------------------------------------------------ #
    # Validation
    # ------------------------------------------------------------------ #

    @staticmethod
    def _validate_permission_data(
        data: dict[str, Any],
        require_id: bool = True,
    ) -> None:
        """Validasi field dasar permission."""

        if not isinstance(data, dict):
            raise DatabaseValidationError(
                "Data permission harus berupa dictionary."
            )

        if not data:
            raise DatabaseValidationError(
                "Data permission tidak boleh kosong."
            )

        if require_id:
            permission_id = str(
                data.get("permission_id", "")
            ).strip()

            if not permission_id:
                raise DatabaseValidationError(
                    "permission_id wajib diisi."
                )

        for field in (
            "module",
            "action",
            "permission_code",
        ):
            value = str(data.get(field, "")).strip()

            if not value:
                raise DatabaseValidationError(
                    f"{field} wajib diisi."
                )

        status = str(
            data.get("status", "")
        ).strip()

        if status and status.upper() not in {
            "AKTIF",
            "NONAKTIF",
        }:
            raise DatabaseValidationError(
                "status permission harus AKTIF atau NONAKTIF."
            )