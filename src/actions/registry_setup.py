# /home/nitesane98/Documents/Sistadim-ERP/src/actions/registry_setup.py
"""Registrasi action action yang sudah terverifikasi (P0 read-only).

Setiap action memetakan ke service/report deterministik yang sudah ada dan
menggunakan permission code yang memang didefinisikan di Spreadsheet A
(dBV_PERMISSION). Jika permission belum terverifikasi, action TIDAK
didaftarkan dan masuk ke MIGRATION PLAN.

Mutation actions BELUM didaftarkan pada fase ini (memerlukan Durable
Confirmation Store + verifikasi transaksi Apps Script): masuk MIGRATION PLAN.
"""

from __future__ import annotations

import logging

from src.actions.handlers import (
    delivery_report,
    invoice_due,
    invoice_report,
    production_report,
    receivable_report,
    sales_report,
    unpaid_list,
    whoami,
)
from src.actions.registry import ActionDefinition, ActionRegistry, get_registry
from src.actions.schemas import (
    DeliveryReportParams,
    InvoiceDueParams,
    InvoiceReportParams,
    ProductionReportParams,
    ReceivableReportParams,
    SalesReportParams,
    UnpaidListParams,
    WhoamiParams,
)

logger = logging.getLogger(__name__)


def build_registry() -> ActionRegistry:
    registry = get_registry()

    definitions = [
        ActionDefinition(
            name="sales.report",
            permission="penjualan.read",
            params_model=SalesReportParams,
            handler=sales_report,
            mutation=False,
            requires_confirmation=False,
            description="Laporan penjualan (hari ini / tanggal / bulan / terbaru).",
        ),
        ActionDefinition(
            name="delivery.report",
            permission="pengiriman.read",
            params_model=DeliveryReportParams,
            handler=delivery_report,
            mutation=False,
            requires_confirmation=False,
            description="Laporan pengiriman dari blok operasional Spreadsheet C.",
        ),
        ActionDefinition(
            name="production.report",
            permission="produksi.read",
            params_model=ProductionReportParams,
            handler=production_report,
            mutation=False,
            requires_confirmation=False,
            description="Laporan produksi dari blok stok Spreadsheet C.",
        ),
        ActionDefinition(
            name="receivable.report",
            permission="invoice.read",
            params_model=ReceivableReportParams,
            handler=receivable_report,
            mutation=False,
            requires_confirmation=False,
            description="Laporan piutang/penerimaan dari Spreadsheet B.",
        ),
        ActionDefinition(
            name="invoice.report",
            permission="invoice.read",
            params_model=InvoiceReportParams,
            handler=invoice_report,
            mutation=False,
            requires_confirmation=False,
            description="Laporan invoice jatuh tempo dari Spreadsheet B.",
        ),
        ActionDefinition(
            name="unpaid.list",
            permission="invoice.read",
            params_model=UnpaidListParams,
            handler=unpaid_list,
            mutation=False,
            requires_confirmation=False,
            description="Daftar piutang yang belum dibayar.",
        ),
        ActionDefinition(
            name="invoice.due",
            permission="invoice.read",
            params_model=InvoiceDueParams,
            handler=invoice_due,
            mutation=False,
            requires_confirmation=False,
            description="Invoice yang jatuh tempo hari ini.",
        ),
        ActionDefinition(
            name="whoami",
            permission="",
            params_model=WhoamiParams,
            handler=whoami,
            mutation=False,
            requires_confirmation=False,
            description="Identitas user ERP (user_id, channel, konversasi).",
        ),
    ]

    for definition in definitions:
        try:
            registry.register(definition)
        except ValueError as exc:
            logger.warning("Action registry skip %s: %s", definition.name, exc)

    return registry


registry = build_registry()

__all__ = ["build_registry", "registry"]