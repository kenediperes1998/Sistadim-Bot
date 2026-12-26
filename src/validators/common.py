# /home/nitesane98/Documents/Sistadim-ERP/src/validators/common.py
from __future__ import annotations
from datetime import datetime
from typing import Any
from src.database.exceptions import DatabaseValidationError

def require_dict(data: Any, name: str = "Data") -> dict:
    if not isinstance(data, dict) or not data:
        raise DatabaseValidationError(f"{name} harus berupa dictionary dan tidak boleh kosong.")
    return data

def require_text(value: Any, field: str) -> str:
    value = str(value or "").strip()
    if not value:
        raise DatabaseValidationError(f"{field} wajib diisi.")
    return value

def validate_date(value: Any, field: str = "tanggal") -> str:
    value = require_text(value, field)
    try:
        datetime.strptime(value, "%d-%m-%Y")
    except ValueError as exc:
        raise DatabaseValidationError(f"{field} harus berformat DD-MM-YYYY.") from exc
    return value
