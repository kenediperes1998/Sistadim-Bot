# /home/nitesane98/Documents/Sistadim-ERP/src/validators/pembayaran_validator.py
from __future__ import annotations
from src.database.exceptions import DatabaseValidationError
class PaymentValidator:
    @staticmethod
    def validate(data, require_id=True):
        if not isinstance(data, dict) or not data: raise DatabaseValidationError("Data pembayaran tidak boleh kosong.")
        if require_id and not str(data.get("id_pembayaran") or "").strip(): raise DatabaseValidationError("id_pembayaran wajib diisi.")
        if not str(data.get("agen") or "").strip(): raise DatabaseValidationError("agen wajib diisi.")
        if not str(data.get("tanggal") or "").strip(): raise DatabaseValidationError("tanggal wajib diisi.")
        try:
            if float(data.get("jumlah_pembayaran") or 0) < 0: raise ValueError
        except (TypeError, ValueError) as exc:
            raise DatabaseValidationError("jumlah_pembayaran harus angka >= 0.") from exc
