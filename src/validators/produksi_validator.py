# /home/nitesane98/Documents/Sistadim-ERP/src/validators/produksi_validator.py
from __future__ import annotations
from typing import Any
from src.database.exceptions import DatabaseValidationError
from src.validators.common import require_dict, require_text


class ProductionValidator:
    """Validator sesuai kolom dB_produksi pada database source."""

    @staticmethod
    def validate(data: dict[str, Any], require_id: bool = True) -> None:
        require_dict(data, "Data produksi")
        if require_id:
            require_text(data.get("production_id"), "production_id")
        ProductionValidator._validate_date(data.get("tanggal_produksi"))
        require_text(data.get("product_id"), "product_id")
        require_text(data.get("nama_product"), "nama_product")
        require_text(data.get("type_product"), "type_product")
        require_text(data.get("shift"), "shift")
        try:
            weight = float(data.get("berat_satuan_kg"))
            if weight <= 0:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise DatabaseValidationError("berat_satuan_kg harus angka > 0.") from exc
        for field in ("mesin_01", "mesin_02", "mesin_03", "total_produksi", "stock_awal", "stock_akhir"):
            try:
                value = float(data.get(field) or 0)
                if value < 0:
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise DatabaseValidationError(f"{field} harus angka >= 0.") from exc
        expected = ProductionValidator.calculate_total(data)
        actual = float(data.get("total_produksi") or 0)
        if abs(expected - actual) > 1e-9:
            raise DatabaseValidationError("total_produksi harus sama dengan mesin_01 + mesin_02 + mesin_03.")

    @staticmethod
    def _validate_date(value: Any) -> None:
        text = str(value or "").strip()
        if not text:
            raise DatabaseValidationError("tanggal_produksi wajib diisi.")
        from datetime import datetime
        for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
            try:
                datetime.strptime(text, fmt)
                return
            except ValueError:
                pass
        raise DatabaseValidationError("tanggal_produksi harus berformat YYYY-MM-DD atau DD-MM-YYYY.")

    @staticmethod
    def calculate_total(data: dict[str, Any]) -> float:
        return sum(float(data.get(k) or 0) for k in ("mesin_01", "mesin_02", "mesin_03"))
