# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/commands/laporan_command.py
"""[FIX-AUDIT-05] Import modul aktual: laporan_service, bukan report_service."""
from src.services.laporan_service import ReportService


class ReportCommand:
    def __init__(self, repository):
        self.service = ReportService(repository)

    def execute(self, report_type, parameter=None, parameter_type=None):
        return self.service.run(report_type, parameter, parameter_type)