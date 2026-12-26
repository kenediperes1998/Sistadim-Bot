# /home/nitesane98/Documents/Sistadim-ERP/src/auth/scope.py

from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.repositories.user_scope_repository import UserScopeRepository


class ScopeAuthorization:
    """Evaluator scope authorization user."""

    def __init__(
        self,
        user_scope_repository: UserScopeRepository | None = None,
    ):
        self.repository = user_scope_repository or UserScopeRepository()

    def get_user_scopes(self, user_id: str) -> list[dict[str, Any]]:
        """Mengambil seluruh scope aktif user."""

        self._validate_user(user_id)

        scopes = self.repository.get_by_user(user_id)

        return [
            scope
            for scope in scopes
            if self._is_active(scope.get("status"))
        ]

    def has_scope(
        self,
        user_id: str,
        scope_key: str,
        scope_value: str,
    ) -> bool:
        """Memeriksa apakah user memiliki scope tertentu."""

        self._validate_user(user_id)

        if not scope_key or not str(scope_key).strip():
            raise DatabaseValidationError("scope_key wajib diisi.")

        if not scope_value or not str(scope_value).strip():
            raise DatabaseValidationError("scope_value wajib diisi.")

        scopes = self.repository.get_by_user_scope(
            user_id=user_id,
            scope_key=scope_key,
            scope_value=scope_value,
        )

        return any(
            self._is_active(scope.get("status"))
            for scope in scopes
        )

    def get_scope_values(
        self,
        user_id: str,
        scope_key: str,
    ) -> list[str]:
        """Mengambil seluruh nilai scope aktif user."""

        self._validate_user(user_id)

        if not scope_key or not str(scope_key).strip():
            raise DatabaseValidationError("scope_key wajib diisi.")

        scopes = self.repository.get_by_scope_key(scope_key)

        values: list[str] = []

        for scope in scopes:
            if not self._is_active(scope.get("status")):
                continue

            if str(scope.get("user_id", "")).strip() != str(user_id).strip():
                continue

            value = str(scope.get("scope_value", "")).strip()

            if value and value not in values:
                values.append(value)

        return values

    def check_scope(
        self,
        user_id: str,
        scope_key: str,
        scope_value: str,
    ) -> None:
        """Menolak akses apabila scope tidak dimiliki user."""

        if not self.has_scope(
            user_id=user_id,
            scope_key=scope_key,
            scope_value=scope_value,
        ):
            raise PermissionError(
                f"User '{user_id}' tidak memiliki "
                f"scope '{scope_key}={scope_value}'."
            )

    @staticmethod
    def _validate_user(user_id: str) -> None:
        if not user_id or not str(user_id).strip():
            raise DatabaseValidationError("user_id wajib diisi.")

    @staticmethod
    def _is_active(status: Any) -> bool:
        return str(status or "").strip().upper() == "AKTIF"