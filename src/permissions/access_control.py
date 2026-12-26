# /home/nitesane98/Documents/Sistadim-ERP/src/permissions/access_control.py
from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.repositories.permission_repository import PermissionRepository
from src.repositories.role_repository import RoleRepository
from src.repositories.role_permission_repository import (
    RolePermissionRepository,
)
from src.repositories.user_role_repository import UserRoleRepository


class AccessControl:
    """
    Authorization evaluator berbasis relasi user-role-permission.

    Alur:
        user -> user_role -> role -> role_permission -> permission

    AccessControl hanya mengevaluasi hak akses.
    Operasi penyimpanan tetap dilakukan oleh repository.
    """

    _ACTIVE = "AKTIF"
    _ENABLED = {"AKTIF", "ACTIVE", "1", "TRUE", "YA", "YES", "Y"}

    def __init__(
        self,
        user_role_repository=None,
        role_permission_repository=None,
        permission_repository=None,
        role_repository=None,
    ):
        self._user_role_repository = user_role_repository
        self._role_permission_repository = role_permission_repository
        self._permission_repository = permission_repository
        self._role_repository = role_repository

    @property
    def user_role_repository(self):
        if self._user_role_repository is None:
            self._user_role_repository = UserRoleRepository()
        return self._user_role_repository

    @property
    def role_permission_repository(self):
        if self._role_permission_repository is None:
            self._role_permission_repository = (
                RolePermissionRepository()
            )
        return self._role_permission_repository

    @property
    def permission_repository(self):
        if self._permission_repository is None:
            self._permission_repository = PermissionRepository()
        return self._permission_repository

    @property
    def role_repository(self):
        if self._role_repository is None:
            self._role_repository = RoleRepository()
        return self._role_repository

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def has_permission(
        self,
        user_id: str,
        permission_code: str,
    ) -> bool:
        self._validate_input(user_id, "user_id")
        self._validate_input(permission_code, "permission_code")

        permission = self.permission_repository.get_by_code(
            permission_code
        )
        if not permission:
            return False

        if not self._is_active(permission.get("status")):
            return False

        permission_id = str(
            permission.get("permission_id", "")
        ).strip()
        if not permission_id:
            return False

        user_roles = self.user_role_repository.get_by_user(user_id)

        for user_role in user_roles:
            if not self._is_active(user_role.get("status")):
                continue

            role_id = str(user_role.get("role_id", "")).strip()
            if not role_id:
                continue

            role = self.role_repository.get_by_id(role_id)
            if (
                role
                and self._is_active(role.get("status"))
                and self._is_enabled(role.get("full_access"))
            ):
                return True

            role_permissions = (
                self.role_permission_repository.get_by_role(role_id)
            )
            for rp in role_permissions:
                if not self._is_active(rp.get("status")):
                    continue
                linked = str(
                    rp.get("permission_id", "")
                ).strip()
                if linked == permission_id:
                    return True

        return False

    def require_permission(
        self,
        user_id: str,
        permission_code: str,
    ) -> None:
        if not self.has_permission(
            user_id=user_id,
            permission_code=permission_code,
        ):
            raise PermissionError(
                f"User '{user_id}' tidak memiliki "
                f"permission '{permission_code}'."
            )

    def get_user_permissions(
        self,
        user_id: str,
    ) -> list[dict[str, Any]]:
        self._validate_input(user_id, "user_id")

        permissions: list[dict[str, Any]] = []
        seen: set[str] = set()

        user_roles = self.user_role_repository.get_by_user(user_id)

        for user_role in user_roles:
            if not self._is_active(user_role.get("status")):
                continue

            role_id = str(user_role.get("role_id", "")).strip()
            if not role_id:
                continue

            role = self.role_repository.get_by_id(role_id)
            if (
                role
                and self._is_active(role.get("status"))
                and self._is_enabled(role.get("full_access"))
            ):
                for permission in self.permission_repository.active():
                    permission_id = str(
                        permission.get("permission_id", "")
                    ).strip()
                    if permission_id and permission_id not in seen:
                        seen.add(permission_id)
                        permissions.append(permission)
                continue

            role_permissions = (
                self.role_permission_repository.get_by_role(role_id)
            )
            for rp in role_permissions:
                if not self._is_active(rp.get("status")):
                    continue

                permission_id = str(
                    rp.get("permission_id", "")
                ).strip()
                if not permission_id or permission_id in seen:
                    continue

                permission = self.permission_repository.get_by_id(
                    permission_id
                )
                if not permission or not self._is_active(
                    permission.get("status")
                ):
                    continue

                seen.add(permission_id)
                permissions.append(permission)

        return permissions

    def get_user_permission_codes(
        self,
        user_id: str,
    ) -> list[str]:
        permissions = self.get_user_permissions(user_id)
        codes: list[str] = []
        for permission in permissions:
            code = str(
                permission.get("permission_code", "")
            ).strip()
            if code and code not in codes:
                codes.append(code)
        return codes

    def get_user_roles(
        self,
        user_id: str,
    ) -> list[dict[str, Any]]:
        self._validate_input(user_id, "user_id")

        roles: list[dict[str, Any]] = []
        seen: set[str] = set()

        for user_role in self.user_role_repository.get_by_user(user_id):
            if not self._is_active(user_role.get("status")):
                continue

            role_id = str(user_role.get("role_id", "")).strip()
            if not role_id or role_id in seen:
                continue
            seen.add(role_id)
            roles.append(user_role)

        return roles

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _validate_input(value: str, field_name: str) -> None:
        if not value or not str(value).strip():
            raise DatabaseValidationError(
                f"{field_name} wajib diisi."
            )

    @classmethod
    def _is_active(cls, status: Any) -> bool:
        return str(status or "").strip().upper() == cls._ACTIVE

    @classmethod
    def _is_enabled(cls, value: Any) -> bool:
        return str(value or "").strip().upper() in cls._ENABLED