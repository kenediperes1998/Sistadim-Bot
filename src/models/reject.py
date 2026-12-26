# /home/nitesane98/Documents/Sistadim-ERP/src/models/reject.py
from dataclasses import dataclass
@dataclass
class Reject:
    reject_id: str
    production_id: str = ""
    product_id: str = ""
    jumlah: str = ""
    keterangan: str = ""
