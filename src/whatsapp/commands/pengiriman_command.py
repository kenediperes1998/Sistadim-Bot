# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/commands/pengiriman_command.py
"""[FIX-AUDIT-02] Import modul aktual: pengiriman_report, bukan delivery_report."""
from src.reports.pengiriman_report import DeliveryReport


class DeliveryCommand:
    def __init__(self, repository):
        self.report = DeliveryReport(repository)

    def execute(self, parameter=None, parameter_type=None):
        return self.report.generate(parameter, parameter_type)