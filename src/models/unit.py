# /home/nitesane98/Documents/Sistadim-ERP/src/models/unit.py
from dataclasses import dataclass
@dataclass
class Unit:
    unit_id: str
    nama_satuan: str = ""
    status: str = ""
