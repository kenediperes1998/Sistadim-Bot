# /home/nitesane98/Documents/Sistadim-ERP/src/models/komisi.py
from dataclasses import dataclass
@dataclass
class Commission:
    commission_id: str
    transaction_id: str = ""
    jumlah: str = ""
    status: str = ""
