# /home/nitesane98/Documents/Sistadim-ERP/src/models/produksi.py
from dataclasses import dataclass


@dataclass
class Production:
    production_id: str
    product_id: str
    tanggal_produksi: str
    nama_product: str
    type_product: str
    berat_satuan_kg: float
    shift: str
    mesin_01: float = 0
    mesin_02: float = 0
    mesin_03: float = 0
    total_produksi: float = 0
    stock_awal: float = 0
    stock_akhir: float = 0
    keterangan: str = ""
    catatan: str = ""
    created_by: str = ""
    created_at: str = ""


# === [POINT A.7] Alias: production → produksi ===
Produksi = Production