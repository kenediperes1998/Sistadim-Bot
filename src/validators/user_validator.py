# /home/nitesane98/Documents/Sistadim-ERP/src/validators/user_validator.py
from __future__ import annotations

from typing import Any

from src.database.exceptions import DatabaseValidationError
from src.validators.common import require_dict, require_text


class UserValidator:
    @staticmethod
    def validate(data: dict[str, Any], require_id: bool = True) -> None:
        require_dict(data, "Data user")
        if require_id:
            require_text(data.get("user_id"), "user_id")
        require_text(data.get("username"), "username")
        require_text(data.get("nama"), "nama")
        require_text(data.get("jabatan"), "jabatan")
        require_text(data.get("nomor_whatsapp"), "nomor_whatsapp")
        require_text(data.get("role_id"), "role_id")
        if "status" in data and data["status"] is not None:
            require_text(data.get("status"), "status")
        if "password" in data and data["password"] is not None and not str(data["password"]):
            raise DatabaseValidationError("password tidak boleh kosong.")
        if "password_hash" in data and data["password_hash"] is not None and not str(data["password_hash"]):
            raise DatabaseValidationError("password_hash tidak boleh kosong.")
