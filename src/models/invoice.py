# /home/nitesane98/Documents/Sistadim-ERP/src/models/invoice.py
from dataclasses import dataclass
@dataclass
class Invoice:
    invoice_id: str
    tanggal_invoice: str = ""
    tanggal_jatuh_tempo: str = ""
    customer_id: str = ""
    status: str = ""
    subtotal: str = ""
