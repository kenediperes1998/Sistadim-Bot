# /home/nitesane98/Documents/Sistadim-ERP/api/routes/pembayaran.py
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException

from api.dependencies.scope import assert_b_sheet, filter_b
from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.core.exceptions import GatewayError
from src.services.mutation_audit import (
    MutationAuditError, run_mutation_with_audit,
)
from src.services.pembayaran_service import PaymentService


router = APIRouter(prefix="/payment", tags=["Payment"])
service = PaymentService()


@router.get("/")
def list_payment(
    sheet_name: str | None = None,
    session: Session = Depends(require_permission("pembayaran.read")),
):
    if sheet_name:
        assert_b_sheet(session, sheet_name)
        return service.list_payments(sheet_name)

    sheets = (
        service.adapter.client.request("LIST_SHEETS", "", source="B")
        or []
    )
    allowed = filter_b(
        session, [str(s) for s in sheets if str(s).strip()]
    )
    out: list[dict[str, Any]] = []
    for sheet in allowed:
        out.extend(service.list_payments(sheet))
    return out


@router.get("/summary")
def summary_payment(
    sheet_name: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    session: Session = Depends(require_permission("pembayaran.read")),
):
    """Ringkasan pembayaran masuk (user-input) per agen."""
    if sheet_name:
        assert_b_sheet(session, sheet_name)
    try:
        return service.summary_pembayaran(
            sheet_name,
            start_date=start_date,
            end_date=end_date,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/by-date/{sheet_name}/{tanggal}")
def get_payment_by_date(
    sheet_name: str,
    tanggal: str,
    customer: str | None = None,
    session: Session = Depends(require_permission("pembayaran.read")),
):
    assert_b_sheet(session, sheet_name)
    try:
        return service.get_payment(
            sheet_name, tanggal, customer=customer,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/")
def create_payment(
    data: dict[str, Any],
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session: Session = Depends(require_permission("pembayaran.create")),
):
    """Catat pembayaran berdasarkan (sheet_name, tanggal).

    Body wajib: `sheet_name`, `tanggal` (DD-MM-YYYY), `amount`.
    Body opsional: `customer` (untuk disambiguasi bila >1 transaksi).
    """
    sheet_name = str(data.get("sheet_name") or "").strip()
    tanggal = data.get("tanggal")
    amount = data.get("amount")
    customer = data.get("customer")

    if not sheet_name:
        raise HTTPException(status_code=422, detail="sheet_name wajib diisi.")
    if tanggal in (None, ""):
        raise HTTPException(status_code=422, detail="tanggal wajib diisi.")
    if amount in (None, ""):
        raise HTTPException(status_code=422, detail="amount wajib diisi.")

    assert_b_sheet(session, sheet_name)

    try:
        result = run_mutation_with_audit(
            lambda: service.record_payment(
                sheet_name, tanggal, amount, customer=customer,
            ),
            user_id=session.user_id,
            entity_type="pembayaran",
            entity_id=f"{sheet_name}:{tanggal}",
            action="PaymentRecorded",
            request_id=x_request_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except GatewayError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except MutationAuditError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {
        "ok": True,
        "message": (
            "Pembayaran tercatat pada staging_master.pembayaran. "
            "Push ke Spreadsheet kolom J akan dilakukan oleh "
            "tunneling_service."
        ),
        "data": result,
    }


@router.put("/{record_id}")
def update_payment(
    record_id: str,
    data: dict[str, Any],
    session: Session = Depends(require_permission("pembayaran.update")),
):
    raise HTTPException(
        status_code=409,
        detail=(
            "UPDATE pembayaran langsung dilarang; gunakan "
            "endpoint rekam pembayaran (POST /payment/)."
        ),
    )