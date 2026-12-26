# /home/nitesane98/Documents/Sistadim-ERP/src/validators/pendapatan_validator.py
from __future__ import annotations
from src.database.exceptions import DatabaseValidationError
class ReceivableValidator:
    @staticmethod
    def validate(data):
        if not isinstance(data,dict) or not data: raise DatabaseValidationError("Data piutang tidak boleh kosong.")
