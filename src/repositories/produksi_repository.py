# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/produksi_repository.py
from __future__ import annotations

from src.adapters.spreadsheet_c.operasional import CProductionAdapter


class ProductionRepository:
    """Compatibility facade untuk produksi di PostgreSQL (operasional.*).

    [FIX A7-1] `get_by_id()` sekarang mem-parse record_id berbentuk
    `<sheet>:<keterangan>` dan mencari produk di adapter — konsisten
    dengan `ProductionService.get_production_detail()`.
    """

    WORKSHEET_NAME = None
    ID_COLUMN = 'production_id'
    DATE_COLUMN = 'tanggal_produksi'

    def __init__(self, repository=None, query=None,
                 worksheet_name=None, adapter=None):
        self.adapter = adapter or CProductionAdapter()
        self.worksheet_name = worksheet_name

    def select_shift(self, day, shift):
        raw = str(shift or '').strip().upper()
        if raw.startswith('S') and raw[1:].isdigit():
            token = raw
        elif raw.isdigit():
            token = f'S{raw}'
        else:
            raise ValueError(
                f'Shift tidak dikenali (gunakan 1, 2, S1, atau S2): {shift}'
            )
        self.worksheet_name = self.adapter.get_sheet(str(day).zfill(2), token)
        return self.worksheet_name

    def headers(self):
        if not self.worksheet_name:
            raise ValueError(
                'Worksheet produksi belum dipilih. Gunakan select_shift(day, shift).'
            )
        return self.adapter.headers(self.worksheet_name)

    def all(self):
        if not self.worksheet_name:
            raise ValueError(
                'Worksheet produksi belum dipilih. Gunakan select_shift(day, shift).'
            )
        return self.adapter.read(self.worksheet_name)

    def get_by_id(self, production_id):
        """[FIX A7-1] Parse `<sheet>:<keterangan>` → cari produk di adapter."""
        value = str(production_id or "").strip()
        if ":" not in value:
            raise ValueError(
                "production record_id harus SHEET:KETERANGAN "
                "(contoh '01 S1:ES KRISTAL')."
            )
        sheet, keterangan = value.rsplit(":", 1)
        sheet, keterangan = sheet.strip(), keterangan.strip()
        if not sheet or not keterangan:
            raise ValueError("production record_id tidak valid.")
        parts = sheet.split()
        if len(parts) != 2:
            raise ValueError("Bagian sheet harus '<tanggal> <shift>'.")
        data = self.adapter.get_production(parts[0], parts[1])
        target = " ".join(keterangan.upper().split())
        for product in data.get("products", []):
            if " ".join(str(product.get("keterangan") or "").upper().split()) == target:
                return {
                    **product,
                    "record_id": f"{sheet}:{str(product.get('keterangan') or '').strip()}",
                    "sheet": data["sheet"],
                }
        raise KeyError(f"Detail produksi tidak ditemukan untuk {production_id}.")

    def get_by_date(self, date_value):
        raise ValueError(
            'Produksi membutuhkan konteks shift untuk membaca sheet C. '
            'Gunakan report produksi yang melakukan discovery shift.'
        )

    def create(self, data):
        raise ValueError(
            'CREATE produksi tidak boleh menulis secara generik; '
            'gunakan workflow produksi DRAFT → APPROVED → POSTED.'
        )

    def update(self, production_id, data):
        raise ValueError(
            'UPDATE produksi langsung tidak diizinkan; gunakan workflow status produksi.'
        )

    def delete(self, production_id):
        raise ValueError(
            'DELETE produksi tidak diizinkan untuk transaksi produksi; '
            'gunakan pembatalan sesuai business logic.'
        )


ProduksiRepository = ProductionRepository