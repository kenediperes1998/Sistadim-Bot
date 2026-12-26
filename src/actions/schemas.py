# /home/nitesane98/Documents/Sistadim-ERP/src/actions/schemas.py

from __future__ import annotations

from decimal import Decimal
from datetime import date
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class OpenClawActionRequest(BaseModel):
    """Canonical request from OpenClaw to FastAPI Action Gateway."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    request_id: str = Field(min_length=1, max_length=160)
    conversation_id: str = Field(min_length=1, max_length=160)
    channel: Literal["whatsapp", "web", "webchat"]
    action: str = Field(min_length=1, max_length=100)
    parameters: dict[str, Any] = Field(default_factory=dict)
    original_text: str | None = Field(default=None, max_length=4000)

    @field_validator("action")
    @classmethod
    def validate_action_format(cls, v: str) -> str:
        v = v.strip().lower()
        if not v:
            raise ValueError("action tidak boleh kosong")
        if not all(c.isalnum() or c == "." for c in v):
            raise ValueError("action hanya boleh mengandung alfanumerik dan titik")
        return v


class ActionConfirmationRequest(BaseModel):
    """Request to confirm a pending mutation action."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    confirmation_token: str = Field(min_length=1, max_length=160)
    request_id: str = Field(min_length=1, max_length=160)


class ToolCatalogResponse(BaseModel):
    """Tool catalog for OpenClaw - lists available actions with metadata."""

    model_config = ConfigDict(extra="forbid")

    tools: list["ToolInfo"]


class ToolInfo(BaseModel):
    """Individual tool/action metadata for OpenClaw."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    parameters_schema: dict[str, Any]
    mutation: bool
    requires_confirmation: bool
    permission: str


# ============================================================
# Typed Parameter Models per Action
# ============================================================

class ReportParams(BaseModel):
    """Base params untuk semua laporan (READ-ONLY).

    ``filters`` membawa filter pencarian opsional yang dipetakan ke
    kolom Google Spreadsheet (nama_customer/agen, product_id/produk,
    mobil, supir, shift, mesin, status, ambil_kirim, dst). Filter yang
    tidak dikenali diabaikan oleh report terkait.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    parameter: str | None = None
    parameter_type: str | None = None
    filters: dict[str, Any] | None = None


class SalesReportParams(ReportParams):
    pass


class DeliveryReportParams(ReportParams):
    pass


class ProductionReportParams(ReportParams):
    pass


class ReceivableReportParams(ReportParams):
    pass


class InvoiceReportParams(ReportParams):
    pass


class UnpaidListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InvoiceDueParams(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    parameter: str | None = None
    parameter_type: str | None = None
    filters: dict[str, Any] | None = None


class InputProductionParams(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    nama_product: str = Field(min_length=1, max_length=100)
    type_product: str = Field(min_length=1, max_length=100)
    berat_satuan_kg: Decimal = Field(gt=0)
    shift: Literal["Shift 1", "Shift 2", "Shift 3"]
    mesin_01: Decimal = Field(ge=0)
    mesin_02: Decimal = Field(ge=0)
    mesin_03: Decimal = Field(ge=0)
    stock_awal: Decimal = Field(ge=0)
    stock_akhir: Decimal = Field(ge=0)
    catatan: str | None = Field(default=None, max_length=500)
    tanggal_produksi: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class InputSalesParams(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    agen: str = Field(min_length=1, max_length=100)
    product_column: Literal[
        "Es Kristal Kecil 20Kg",
        "Es Kristal Kecil 10Kg",
        "Es Kristal Tanggung 20Kg",
        "Es Kristal Tanggung 10Kg",
        "Es Serut 20Kg",
    ]
    qty: Decimal = Field(gt=0)
    harga: Decimal = Field(ge=0)
    jatuh_tempo: str | None = Field(default=None, pattern=r"^\d{2}/\d{2}/\d{4}$")
    pembayaran: Decimal = Field(ge=0)
    ambil_kirim: Literal["Ambil", "Kirim", ""] = ""


class InputDeliveryParams(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    nama_product: str = Field(min_length=1, max_length=100)
    qty_pengiriman: Decimal = Field(gt=0)
    nama_customer: str = Field(min_length=1, max_length=100)
    alamat_pengiriman: str | None = Field(default="", max_length=500)
    nomor_mobil: str | None = Field(default="", max_length=50)
    keterangan: str | None = Field(default="", max_length=500)


class CctvValidationParams(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    delivery_id: str = Field(min_length=1, max_length=50)
    qty_verifikasi: Decimal = Field(ge=0)
    catatan: str | None = Field(default=None, max_length=500)


class PaymentCreateParams(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    invoice_id: str = Field(min_length=1, max_length=100)
    amount: Decimal = Field(gt=0)
    payment_date: date | None = None


class CommissionPaymentParams(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    record_id: str = Field(min_length=1, max_length=100)
    amount: Decimal = Field(gt=0)


class GenericReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    record_id: str | None = Field(default=None, max_length=100)
    filters: dict[str, Any] | None = None
    limit: int | None = Field(default=None, ge=1, le=1000)
    offset: int | None = Field(default=None, ge=0)


class WhoamiParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


PARAM_MODELS: dict[str, type[BaseModel]] = {
    "sales.report": SalesReportParams,
    "delivery.report": DeliveryReportParams,
    "production.report": ProductionReportParams,
    "receivable.report": ReceivableReportParams,
    "invoice.report": InvoiceReportParams,
    "unpaid.list": UnpaidListParams,
    "invoice.due": InvoiceDueParams,
    "production.create": InputProductionParams,
    "sales.create": InputSalesParams,
    "delivery.create": InputDeliveryParams,
    "cctv.validate": CctvValidationParams,
    "payment.create": PaymentCreateParams,
    "commission.pay": CommissionPaymentParams,
    "user.read": GenericReadParams,
    "customer.read": GenericReadParams,
    "product.read": GenericReadParams,
    "sales.read": GenericReadParams,
    "invoice.read": GenericReadParams,
    "payment.read": GenericReadParams,
    "delivery.read": GenericReadParams,
    "production.read": GenericReadParams,
    "commission.read": GenericReadParams,
    "whoami": WhoamiParams,
}


def get_param_model(action: str) -> type[BaseModel] | None:
    return PARAM_MODELS.get(action.lower())


__all__ = [
    "OpenClawActionRequest",
    "ActionConfirmationRequest",
    "ToolCatalogResponse",
    "ToolInfo",
    "ReportParams",
    "SalesReportParams",
    "DeliveryReportParams",
    "ProductionReportParams",
    "ReceivableReportParams",
    "InvoiceReportParams",
    "UnpaidListParams",
    "InvoiceDueParams",
    "InputProductionParams",
    "InputSalesParams",
    "InputDeliveryParams",
    "CctvValidationParams",
    "PaymentCreateParams",
    "CommissionPaymentParams",
    "GenericReadParams",
    "WhoamiParams",
    "PARAM_MODELS",
    "get_param_model",
]