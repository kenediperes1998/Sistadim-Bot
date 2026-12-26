# /home/nitesane98/Documents/Sistadim-ERP/api/routes/reject.py
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Header

from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.services.reject_service import RejectService
from src.services.mutation_audit import run_mutation_with_audit, MutationAuditError


router = APIRouter(prefix="/reject", tags=["Reject"])
service = RejectService()


@router.get("/")
def list_reject(session: Session = Depends(require_permission("riject.read"))):
    return service.list_rejects()


@router.get("/{record_id}")
def get_reject(
    record_id: str,
    session: Session = Depends(require_permission("riject.read")),
):
    try:
        return service.get_reject(record_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/")
def create_reject(
    data: dict[str, Any],
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session: Session = Depends(require_permission("riject.create")),
):
    try:
        return run_mutation_with_audit(
            lambda: service.create_reject(data),
            user_id=session.user_id,
            entity_type="riject",
            entity_id=str(data.get("reject_id") or data.get("id") or ""),
            action="CREATE",
            request_id=x_request_id,
        )
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.put("/{record_id}")
def update_reject(
    record_id: str,
    data: dict[str, Any],
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session: Session = Depends(require_permission("riject.update")),
):
    try:
        before = service.get_reject(record_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    try:
        return run_mutation_with_audit(
            lambda: service.update_reject(record_id, data),
            user_id=session.user_id,
            entity_type="riject",
            entity_id=record_id,
            action="UPDATE",
            before_data=before,
            request_id=x_request_id,
        )
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.delete("/{record_id}")
def delete_reject(
    record_id: str,
    session: Session = Depends(require_permission("riject.cancel")),
):
    raise HTTPException(
        409,
        "DELETE reject dilarang; gunakan cancel sesuai business logic.",
    )