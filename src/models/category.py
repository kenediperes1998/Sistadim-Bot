# /home/nitesane98/Documents/Sistadim-ERP/src/models/category.py
from dataclasses import dataclass
@dataclass
class Category:
    category_id: str
    nama_category: str = ""
    status: str = ""
