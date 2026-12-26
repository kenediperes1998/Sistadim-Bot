# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/commands/produksi_command.py
"""[FIX-AUDIT-03] Import modul aktual: produksi_report, bukan production_report."""
from src.reports.produksi_report import ProductionReport


class ProductionCommand:
    def __init__(self, repository):
        self.report = ProductionReport(repository)

    def execute(self, parameter=None, parameter_type=None):
        return self.report.generate(parameter, parameter_type)