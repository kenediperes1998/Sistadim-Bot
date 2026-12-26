# /home/nitesane98/Documents/Sistadim-ERP/src/models/pengiriman.py
from dataclasses import dataclass
@dataclass
class Delivery:
    delivery_id: str
    tanggal_pengiriman: str
    customer_id: str = ""
    nama_produk: str = ""
    type_product: str = ""
    berat_satuan: str = ""
    berat_total: str = ""
    keterangan: str = ""
