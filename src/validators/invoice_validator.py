# /home/nitesane98/Documents/Sistadim-ERP/src/validators/invoice_validator.py
from __future__ import annotations
from src.database.exceptions import DatabaseValidationError
class InvoiceValidator:
    @staticmethod
    def validate(data, require_id=True):
        if not isinstance(data,dict) or not data: raise DatabaseValidationError("Data invoice tidak boleh kosong.")
        if require_id and not str(data.get("invoice_id") or "").strip(): raise DatabaseValidationError("invoice_id wajib diisi.")
