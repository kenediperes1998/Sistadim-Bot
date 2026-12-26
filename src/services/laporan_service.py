# /home/nitesane98/Documents/Sistadim-ERP/src/services/laporan_service.py
"""[FIX-INTEGRASI-6] `ReportService` sebelumnya mem-pass instance Report
sebagai argumen `service` ke Report constructor:

    self.delivery = DeliveryReport(service=factory(DeliveryReport))

Di mana `factory = lambda cls: cls()` → `DeliveryReport()`, sehingga
`DeliveryReport(service=DeliveryReport())`. Akibatnya
`self.service.adapter` pada `DeliveryReport.generate` tidak ada → error.

Perbaikan: konstruktor eksplisit per Report, dengan opsi DI yang menerima
service yang sesuai (DeliveryService/ProductionService/ReceivableService).
"""
from __future__ import annotations

from typing import Any

from src.cache.decorators import cached
from src.reports.pengiriman_report import DeliveryReport
from src.reports.produksi_report import ProductionReport
# [FIX C-05] `penerimaan_report` → `pendapatan_report`.
from src.reports.pendapatan_report import ReceivableReport
from src.services.pengiriman_service import DeliveryService
from src.services.produksi_service import ProductionService
from src.services.pendapatan_service import ReceivableService


class ReportService:
    """Facade laporan lintas modul.

    Setiap Report diinstansiasi dengan service defaultnya masing-masing
    (yang membaca dari PostgreSQL via adapter B/C). Parameter `*_service`
    disediakan untuk DI/testing tanpa mengubah perilaku produksi.
    """

    def __init__(
        self,
        *,
        delivery_service: DeliveryService | None = None,
        production_service: ProductionService | None = None,
        receivable_service: ReceivableService | None = None,
    ):
        self.delivery = DeliveryReport(service=delivery_service)
        self.production = ProductionReport(service=production_service)
        self.receivable = ReceivableReport(service=receivable_service)

    @cached(
        domain="reports",
        ttl=300,
        key=lambda self, report_type, parameter, parameter_type:
            f"run:{report_type}:{parameter}:{parameter_type}",
    )
    def run(
        self,
        report_type: str,
        parameter: Any = None,
        parameter_type: Any = None,
    ):
        report_type = str(report_type or "").strip().lower()
        if report_type == "delivery":
            return self.delivery.generate(parameter, parameter_type)
        if report_type == "production":
            return self.production.generate(parameter, parameter_type)
        if report_type == "receivable":
            return self.receivable.generate(parameter, parameter_type)
        if report_type == "unpaid":
            return self.receivable.unpaid_list()
        if report_type == "due_today":
            return self.receivable.due_today()
        raise ValueError(f"Report tidak dikenali: {report_type}")


__all__ = ["ReportService"]