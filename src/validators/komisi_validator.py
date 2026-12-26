# /home/nitesane98/Documents/Sistadim-ERP/src/validators/komisi_validator.py
from __future__ import annotations
from src.database.exceptions import DatabaseValidationError
class CommissionValidator:
    @staticmethod
    def validate(data, require_id=True):
        if not isinstance(data,dict) or not data: raise DatabaseValidationError("Data komisi tidak boleh kosong.")
        if require_id and not str(data.get("commission_id") or "").strip(): raise DatabaseValidationError("commission_id wajib diisi.")
