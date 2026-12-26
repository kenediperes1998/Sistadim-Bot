# /home/nitesane98/Documents/Sistadim-ERP/src/services/pengiriman_service.py
"""Delivery service + business rules delivery.

Rule functions dipakai juga oleh sync layer (transform C).
Heavy imports lazy.

[FIX A.6-02] `validate_create` mengembalikan dict lengkap
(`status=DRAFT` + `_validated=True`) yang dapat dikonsumsi pemanggil.
Sebelumnya return diabaikan sehingga validator menjadi deadcode parsial.
"""
from __future__ import annotations

import re
from typing import Any

# ============================================================
# Business rules — delivery
# ============================================================

def norm_text(value: Any) -> str:
    """Uppercase + hapus non-alphanumerik untuk matching mobil/supir."""
    if value is None:
        return ""
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


def build_supir_lookup(rows: list[dict[str, Any]]) -> dict[str, str]:
    """Bangun mapping {mobil: supir, supir: supir} dari data pengiriman."""
    out: dict[str, str] = {}
    for row in rows:
        mobil = norm_text(row.get("mobil"))
        supir = str(row.get("supir_kenek") or "").strip()
        if mobil and supir:
            out[mobil] = supir
        supir_key = norm_text(supir)
        if supir_key and supir:
            out[supir_key] = supir
    return out


def lookup_supir(supir_lookup: dict[str, str], mobil: Any) -> str:
    return supir_lookup.get(norm_text(mobil), "")


# ============================================================
# Service class
# ============================================================

class DeliveryService:
    """Business rules delivery; data dari PostgreSQL (schema operasional.*)."""

    REQUIRED_FIELDS = (
        'tanggal', 'shift', 'kendaraan', 'driver', 'rit',
        'customer', 'produk', 'jumlah',
    )

    def __init__(self, adapter=None):
        if adapter is None:
            from src.adapters.spreadsheet_c.operasional import CDeliveryAdapter
            adapter = CDeliveryAdapter()
        self.adapter = adapter
        from src.services.cctv_service import CCTVValidationService
        self.validator = CCTVValidationService()

    def get_delivery(self, date, shift):
        return self.adapter.get_delivery(date, shift)

    @classmethod
    def validate_create(cls, data):
        """[FIX A.6-02] Return dict lengkap yang dapat dikonsumsi pemanggil.

        Sebelumnya `api/routes/pengiriman.py` dan
        `src/whatsapp/command_handler.py` memanggil method ini hanya
        sebagai guard, dan `return`-nya diabaikan (deadcode parsial).
        Sekarang return berisi `status='DRAFT'` + flag `_validated=True`,
        sementara `raise BusinessRuleError` tetap dipertahankan agar
        guard route tetap berlaku.
        """
        from src.core.exceptions import BusinessRuleError
        missing = [f for f in cls.REQUIRED_FIELDS if data.get(f) in (None, '')]
        if missing:
            raise BusinessRuleError(
                'Delivery: field wajib: ' + ', '.join(missing)
            )
        try:
            if float(data['jumlah']) <= 0:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise BusinessRuleError('Jumlah delivery harus > 0.') from exc
        return {**data, 'status': 'DRAFT', '_validated': True}

    @staticmethod
    def parse_delivery_id(delivery_id: str) -> dict[str, str]:
        value = str(delivery_id or "").strip()
        if ":" not in value:
            raise ValueError(
                "delivery_id harus SHEET:NO_MOBIL (contoh '01 S1:B1234XX')."
            )
        sheet, mobil = value.rsplit(":", 1)
        sheet, mobil = sheet.strip(), mobil.strip()
        if not sheet or not mobil:
            raise ValueError(
                "delivery_id harus SHEET:NO_MOBIL (contoh '01 S1:B1234XX')."
            )
        parts = sheet.split()
        if len(parts) != 2:
            raise ValueError(
                "Bagian sheet harus '<tanggal> <shift>' (contoh '01 S1')."
            )
        return {
            "sheet": sheet,
            "date": parts[0],
            "shift": parts[1],
            "vehicle": mobil,
        }

    def locate_delivery(self, delivery_id: str) -> dict[str, Any]:
        parsed = self.parse_delivery_id(delivery_id)
        data = self.adapter.get_delivery(parsed["date"], parsed["shift"])
        rows = [
            r for r in data.get("rows", [])
            if str(r.get("mobil") or "").strip() == parsed["vehicle"]
        ]
        if not rows:
            raise KeyError(f"Delivery tidak ditemukan untuk {delivery_id}.")
        return {**data, "delivery_id": delivery_id, "rows": rows}

    def validate_cctv(
        self, delivery_id: str, cctv_payload: dict[str, Any]
    ) -> dict[str, Any]:
        resolved = self.locate_delivery(delivery_id)
        parsed = self.parse_delivery_id(delivery_id)
        row = resolved["rows"][0]
        delivery = {
            "date": parsed["date"],
            "shift": parsed["shift"],
            "vehicle": parsed["vehicle"],
            "rit": "",
            "products": row.get("quantities") or {},
        }
        cctv = {
            **dict(cctv_payload or {}),
            "date": parsed["date"],
            "shift": parsed["shift"],
            "vehicle": parsed["vehicle"],
        }
        result = self.validator.validate(delivery, cctv)
        result["delivery_id"] = delivery_id
        return result


# === [POINT A.6] Alias: delivery → pengiriman ===
PengirimanService = DeliveryService

__all__ = [
    "DeliveryService",
    "PengirimanService",
    "norm_text", "build_supir_lookup", "lookup_supir",
]