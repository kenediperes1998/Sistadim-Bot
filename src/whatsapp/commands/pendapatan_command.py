# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/commands/pendapatan_command.py
"""[FIX-AUDIT-04] Import modul aktual: pendapatan_report, bukan receivable_report."""
from src.reports.pendapatan_report import ReceivableReport


class ReceivableCommand:
    def __init__(self, repository):
        self.report = ReceivableReport(repository)

    def execute(self, parameter=None, parameter_type=None):
        return self.report.generate(parameter, parameter_type)