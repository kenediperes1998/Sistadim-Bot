# /home/nitesane98/Documents/Sistadim-ERP/api/routes/units.py
"""[FIX-AUDIT-13] Multi-statement dipecah ke baris terpisah."""
from __future__ import annotations
from typing import Any
from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query
from src.auth.dependencies import require_permission
from src.services.mutation_audit import run_mutation_with_audit, MutationAuditError
from src.services.unit_service import UnitService

router = APIRouter(prefix="/units", tags=["Units"])
service = UnitService()


@router.get("/")
def list_all(session=Depends(require_permission("units.read"))):
    return service.list_units()


@router.get("/active")
def list_active(session=Depends(require_permission("units.read"))):
    return service.list_active_units()


@router.get("/inactive")
def list_inactive(session=Depends(require_permission("units.read"))):
    return service.list_inactive_units()


@router.get("/by-name")
def get_by_name(nama_satuan: str = Query(...),
                session=Depends(require_permission("units.read"))):
    return service.get_unit_by_name(nama_satuan)


@router.get("/{id}")
def get_one(id: str, session=Depends(require_permission("units.read"))):
    return service.get_unit(id)


@router.post("/")
def create(
    data: dict[str, Any] = Body(...),
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("units.create")),
):
    try:
        return run_mutation_with_audit(
            lambda: service.create_unit(data),
            user_id=session.user_id, entity_type="unit",
            entity_id=str(data.get("unit_id") or ""),
            action="CREATE", request_id=x_request_id,
        )
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc


@router.put("/{id}")
def update(
    id: str,
    data: dict[str, Any] = Body(...),
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("units.update")),
):
    try:
        before = service.get_unit(id)
        return run_mutation_with_audit(
            lambda: service.update_unit(unit_id=id, data=data),
            user_id=session.user_id, entity_type="unit", entity_id=id,
            action="UPDATE", before_data=before, request_id=x_request_id,
        )
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc


@router.delete("/{id}")
def delete(
    id: str,
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("units.delete")),
):
    try:
        before = service.get_unit(id)
        run_mutation_with_audit(
            lambda: service.delete_unit(id),
            user_id=session.user_id, entity_type="unit", entity_id=id,
            action="DELETE", before_data=before, request_id=x_request_id,
        )
        return {"ok": True,
                "message": "Transaksi master berhasil dihapus sesuai repository.",
                "data": {"id": id}}
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc