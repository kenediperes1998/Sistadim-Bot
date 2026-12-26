# /home/nitesane98/Documents/Sistadim-ERP/src/models/schemas.py
from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field, ConfigDict

class DataPayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    data: dict[str, Any] = Field(default_factory=dict)

class ProductPayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    product_id: str
    nama_product: str
    satuan: str
    harga_default: float
    status: str
    keterangan: str | None = None
    type_product: str | None = None
    berat_satuan_kg: float | None = None

class InvoicePayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    invoice_id: str
    nomor_invoice: str
    tanggal_invoice: str
    customer_id: str
    product_id: str
    total_invoice: float
    status_invoice: str
    jumlah_kantong: float | None = None
    no_po: str | None = None
    nama_customer: str | None = None
    nama_product: str | None = None
    type_product: str | None = None
    berat_satuan_kg: float | None = None
    subtotal: float | None = None
    pajak: float | None = None
    alamat: str | None = None
    tanggal_jatuh_tempo: str | None = None
    created_by: str | None = None
    updated_by: str | None = None

class CCTVValidationRequest(BaseModel):
    delivery_id: str
    tanggal: str
    shift: str
    no_mobil: str
    rit: int
    product_id: str
    jumlah_cctv: float
    jumlah_pengiriman: float

class PaymentPayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    payment_id: str
    tanggal_pembayaran: str
    jumlah: float
    status: str = "DRAFT"
    invoice_id: str | None = None
    metode_pembayaran: str | None = None
    user_id: str | None = None
    verifikator: str | None = None

class RequestPayload(BaseModel):
    request_id: str
    user_id: str | None = None
    nomor_whatsapp: str | None = None
    request_type: str
    module: str
    action: str
    payload: dict[str, Any] = Field(default_factory=dict)
