# /home/nitesane98/Documents/Sistadim-ERP/api/routes/auth.py

from __future__ import annotations

from typing import Any

from src.auth.authentication import Authentication
from src.database.exceptions import DatabaseValidationError


class AuthHandler:
    """Handler API untuk proses autentikasi user."""

    def __init__(
        self,
        authentication: Authentication | None = None,
    ):
        self.authentication = (
            authentication or Authentication()
        )

    def login(
        self,
        username: str,
        password: str,
    ) -> dict[str, Any]:
        """Melakukan autentikasi user."""

        if not username or not str(username).strip():
            raise DatabaseValidationError(
                "username wajib diisi."
            )

        if not password:
            raise DatabaseValidationError(
                "password wajib diisi."
            )

        user = self.authentication.authenticate_or_raise(
            username=str(username).strip(),
            password=password,
        )

        return user