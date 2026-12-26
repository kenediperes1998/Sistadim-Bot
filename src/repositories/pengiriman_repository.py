# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/pengiriman_repository.py
from __future__ import annotations

from src.adapters.spreadsheet_c.operasional import CDeliveryAdapter


class DeliveryRepository:
    """Compatibility facade untuk delivery dari PostgreSQL (operasional.*).

    [FIX A6-1] `get_by_id()` sekarang mengembalikan detail baris delivery
    berdasarkan `<sheet>:<mobil>` — konsisten dengan `DeliveryService.
    locate_delivery()`. Tidak lagi memanggil stub `get_details()` yang
    selalu raise.
    """

    WORKSHEET_NAME = None
    ID_COLUMN = 'delivery_id'
    DATE_COLUMN = 'tanggal_pengiriman'

    def __init__(self, repository=None, query=None,
                 admin_cctv_repository=None, adapter=None):
        self.adapter = adapter or CDeliveryAdapter()

    def sheets(self):
        return self.adapter.sheets()

    def _date_sheets(self, date):
        d = str(date or '').strip()
        return [s for s in self.sheets() if s.startswith(d + ' ') or s.startswith(d)]

    def all(self):
        return [
            {'sheet': s, **self.adapter.get_delivery(s.split(' ', 1)[0],
                                                     s.split(' ', 1)[1])}
            for s in self.sheets() if ' ' in s
        ]

    def headers(self):
        return []

    def get_by_date(self, date):
        if not str(date or '').strip():
            return self.all()
        return [x for x in self.all() if x.get('sheet', '').startswith(str(date).strip())]

    def get_by_id(self, delivery_id):
        """[FIX A6-1] Parse `<sheet>:<mobil>` lalu cari di adapter."""
        value = str(delivery_id or "").strip()
        if ":" not in value:
            raise ValueError(
                "delivery_id harus '<sheet>:<mobil>' "
                "(contoh '01 S1:B1234XX')."
            )
        sheet, mobil = value.rsplit(":", 1)
        sheet, mobil = sheet.strip(), mobil.strip()
        if not sheet or not mobil:
            raise ValueError("delivery_id tidak valid.")
        parts = sheet.split()
        if len(parts) != 2:
            raise ValueError("Bagian sheet harus '<tanggal> <shift>'.")
        data = self.adapter.get_delivery(parts[0], parts[1])
        rows = [r for r in data.get("rows", []) if str(r.get("mobil") or "").strip() == mobil]
        if not rows:
            raise KeyError(f"Delivery tidak ditemukan untuk {delivery_id}.")
        return {**data, "delivery_id": delivery_id, "rows": rows}

    # `get_details` dipertahankan sebagai alias kompatibilitas.
    def get_details(self, delivery_id):
        result = self.get_by_id(delivery_id)
        return result.get("rows", [])

    def insert(self, data):
        raise ValueError(
            'CREATE delivery belum boleh menulis langsung; gunakan workflow '
            'delivery dengan date/shift/vehicle/driver/rit/customer/product/quantity.'
        )

    def update_detail(self, delivery_id, product_id, type_product, data):
        raise ValueError(
            'UPDATE detail delivery langsung tidak diizinkan; '
            'validasi CCTV harus melalui workflow C.'
        )


PengirimanRepository = DeliveryRepository