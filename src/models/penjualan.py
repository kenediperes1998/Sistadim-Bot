# /home/nitesane98/Documents/Sistadim-ERP/src/models/penjualan.py
from dataclasses import dataclass
@dataclass
class Penjualan:
    transaction_id: str
    customer_id: str = ""
    product_id: str = ""
    tanggal: str = ""
    jumlah: str = ""
    harga: str = ""
    total: str = ""
