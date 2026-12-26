# /home/nitesane98/Documents/Sistadim-ERP/src/models/pembayaran.py
from dataclasses import dataclass

@dataclass
class Payment:
    id_pembayaran: int
    id_penerimaan: int
    tanggal: str
    agen: str
    jenis_pembayaran: str
    jumlah_pembayaran: float = 0
    status_pembayaran: str = ""
    status_invoice: str = ""
    piutang_per_invoice: float = 0
    piutang_berjalan: float = 0
    catatan: str = ""
