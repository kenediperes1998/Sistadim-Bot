# /home/nitesane98/Documents/Sistadim-ERP/src/actions/handlers.py
"""Handlers for read-only report actions.

Setiap handler menerima ``context: ExecutionContext`` dan ``params: BaseModel``
yang sudah DIVALIDASI oleh ActionExecutor.

Filter pencarian (``params.filters``) diteruskan apa adanya ke report.
Report bertanggung jawab memetakan filter ke kolom PostgreSQL.

"""

from __future__ import annotations

import logging
from typing import Any

from src.actions.context import ExecutionContext
from src.actions.schemas import (
    InvoiceDueParams,
    ReportParams,
    SalesReportParams,
    DeliveryReportParams,
    ProductionReportParams,
    ReceivableReportParams,
    InvoiceReportParams,
    UnpaidListParams,
    WhoamiParams,
)
from src.reports.pengiriman_report import DeliveryReport
from src.reports.invoice_report import InvoiceReport
from src.reports.pendapatan_report import ReceivableReport
from src.reports.produksi_report import ProductionReport
from src.reports.penjualan_report import PenjualanReport

logger = logging.getLogger(__name__)


def _log(action: str, params: Any) -> None:
    logger.info(
        "REPORT CALL action=%s parameter=%r parameter_type=%r filters=%r",
        action,
        getattr(params, "parameter", None),
        getattr(params, "parameter_type", None),
        getattr(params, "filters", None),
    )


async def sales_report(context: ExecutionContext, params: SalesReportParams) -> dict[str, Any]:
    _log("sales.report", params)
    result = PenjualanReport().generate(
        params.parameter, params.parameter_type, filters=params.filters
    )
    return _report_result(result)


async def delivery_report(context: ExecutionContext, params: DeliveryReportParams) -> dict[str, Any]:
    _log("delivery.report", params)
    result = DeliveryReport().generate(
        params.parameter, params.parameter_type, filters=params.filters
    )
    return _report_result(result)


async def production_report(context: ExecutionContext, params: ProductionReportParams) -> dict[str, Any]:
    _log("production.report", params)
    result = ProductionReport().generate(
        params.parameter, params.parameter_type, filters=params.filters
    )
    return _report_result(result)


async def receivable_report(context: ExecutionContext, params: ReceivableReportParams) -> dict[str, Any]:
    _log("receivable.report", params)
    result = ReceivableReport().generate(
        params.parameter, params.parameter_type, filters=params.filters
    )
    return _report_result(result)


async def invoice_report(context: ExecutionContext, params: InvoiceReportParams) -> dict[str, Any]:
    _log("invoice.report", params)
    result = InvoiceReport().generate(
        params.parameter, params.parameter_type, filters=params.filters
    )
    return _report_result(result)


async def unpaid_list(context: ExecutionContext, params: UnpaidListParams) -> dict[str, Any]:
    _log("unpaid.list", params)
    result = ReceivableReport().unpaid_list()
    return _report_result(result)


async def invoice_due(context: ExecutionContext, params: InvoiceDueParams) -> dict[str, Any]:
    _log("invoice.due", params)
    result = InvoiceReport().generate(
        params.parameter,
        params.parameter_type or "due_soon",
        filters=params.filters,
    )
    return _report_result(result)


async def whoami(context: ExecutionContext, params: WhoamiParams) -> dict[str, Any]:
    return {
        "user_id": context.user_id,
        "conversation_id": context.conversation_id,
        "channel": context.channel,
    }


def _report_result(result: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(result, dict):
        return {"status": "SUCCESS", "data": {}}
    status = str(result.get("status") or "SUCCESS").upper()
    message = str(result.get("message") or "")
    return {"status": status, "message": message}


__all__ = [
    "sales_report", "delivery_report", "production_report",
    "receivable_report", "invoice_report", "unpaid_list",
    "invoice_due", "whoami",
]