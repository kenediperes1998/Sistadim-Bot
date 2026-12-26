# /home/nitesane98/Documents/Sistadim-ERP/api/routes/produksi.py
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from api.dependencies.scope import assert_c_sheet, operational_sheet
from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.services.produksi_service import ProductionService
from src.core.exceptions import BusinessRuleError


router = APIRouter(prefix="/production", tags=["Production"])
service = ProductionService()


@router.get("/")
def list_production(
    date: str = Query(...),
    shift: str = Query(...),
    session: Session = Depends(require_permission("produksi.read")),
):
    sheet = operational_sheet(date, shift)
    assert_c_sheet(session, sheet)
    return service.get_production(date, shift)


@router.get("/{record_id}")
def get_production(
    record_id: str,
    session: Session = Depends(require_permission("produksi.read")),
):
    if ":" not in str(record_id or ""):
        raise HTTPException(422, "record_id harus '<tanggal> <shift>:<keterangan>'.")
    sheet_part = str(record_id).rsplit(":", 1)[0].strip()
    assert_c_sheet(session, sheet_part)
    try:
        return service.get_production_detail(record_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/")
def create_production(
    data: dict[str, Any] = Body(...),
    session: Session = Depends(require_permission("produksi.create")),
):
    try:
        service.validate_create(data)
    except BusinessRuleError as exc:
        raise HTTPException(422, str(exc)) from exc
    raise HTTPException(
        409,
        "CREATE produksi diblokir: Spreadsheet C ber-policy R (RULE 07/08). "
        "Produksi masuk stok hanya setelah POSTED dan inventory_movement built; "
        "gunakan workflow DRAFT → APPROVED → POSTED.",
    )


@router.put("/{record_id}")
def update_production(
    record_id: str,
    data: dict[str, Any] = Body(...),
    session: Session = Depends(require_permission("produksi.update")),
):
    raise HTTPException(409, "UPDATE produksi langsung dilarang; gunakan workflow status/reversal.")


@router.delete("/{record_id}")
def delete_production(
    record_id: str,
    session: Session = Depends(require_permission("produksi.delete")),
):
    raise HTTPException(409, "DELETE produksi dilarang untuk transaksi. Gunakan reversal/cancel.")