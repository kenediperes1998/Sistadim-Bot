# /home/nitesane98/Documents/Sistadim-ERP/api/routes/categories.py
"""[FIX-AUDIT-13] Multi-statement dipecah ke baris terpisah."""
from __future__ import annotations
from typing import Any
from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query
from src.auth.dependencies import require_permission
from src.services.mutation_audit import run_mutation_with_audit, MutationAuditError
from src.services.category_service import CategoryService

router = APIRouter(prefix="/categories", tags=["Categories"])
service = CategoryService()


@router.get("/")
def list_all(session=Depends(require_permission("categories.read"))):
    return service.list_categories()


@router.get("/active")
def list_active(session=Depends(require_permission("categories.read"))):
    return service.list_active_categories()


@router.get("/inactive")
def list_inactive(session=Depends(require_permission("categories.read"))):
    return service.list_inactive_categories()


@router.get("/by-name")
def get_by_name(nama_category: str = Query(...),
                session=Depends(require_permission("categories.read"))):
    return service.get_category_by_name(nama_category)


@router.get("/{id}")
def get_one(id: str, session=Depends(require_permission("categories.read"))):
    return service.get_category(id)


@router.post("/")
def create(
    data: dict[str, Any] = Body(...),
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("categories.create")),
):
    try:
        return run_mutation_with_audit(
            lambda: service.create_category(data),
            user_id=session.user_id, entity_type="category",
            entity_id=str(data.get("category_id") or ""),
            action="CREATE", request_id=x_request_id,
        )
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc


@router.put("/{id}")
def update(
    id: str,
    data: dict[str, Any] = Body(...),
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("categories.update")),
):
    try:
        before = service.get_category(id)
        return run_mutation_with_audit(
            lambda: service.update_category(category_id=id, data=data),
            user_id=session.user_id, entity_type="category", entity_id=id,
            action="UPDATE", before_data=before, request_id=x_request_id,
        )
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc


@router.delete("/{id}")
def delete(
    id: str,
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("categories.delete")),
):
    try:
        before = service.get_category(id)
        run_mutation_with_audit(
            lambda: service.delete_category(id),
            user_id=session.user_id, entity_type="category", entity_id=id,
            action="DELETE", before_data=before, request_id=x_request_id,
        )
        return {"ok": True,
                "message": "Transaksi master berhasil dihapus sesuai repository.",
                "data": {"id": id}}
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc