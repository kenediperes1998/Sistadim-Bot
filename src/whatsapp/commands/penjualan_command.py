# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/commands/penjualan_command.py
from src.services.penjualan_service import PenjualanService
class PenjualanCommand:
    def __init__(self, service=None): self.service=service or PenjualanService()
    def list(self): return self.service.list()
