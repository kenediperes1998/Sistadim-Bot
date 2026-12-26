# /home/nitesane98/Documents/Sistadim-ERP/src/validators/pengiriman_validator.py
from __future__ import annotations
from typing import Any
from src.database.exceptions import DatabaseValidationError
from src.validators.common import require_dict, require_text, validate_date

class DeliveryValidator:
    @staticmethod
    def validate(data: dict[str, Any], require_id: bool = True) -> None:
        require_dict(data, "Data pengiriman")
        if require_id: require_text(data.get("delivery_id"), "delivery_id")
        validate_date(data.get("tanggal_pengiriman"), "tanggal_pengiriman")
        require_text(data.get("nama_produk"), "nama_produk")
        if "berat_total" in data:
            try:
                if float(data["berat_total"]) < 0: raise ValueError
            except (TypeError, ValueError) as exc:
                raise DatabaseValidationError("berat_total harus angka >= 0.") from exc
