# /home/nitesane98/Documents/Sistadim-ERP/api/routes/komisi.py
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException

from api.dependencies.scope import (
    assert_b_sheet,
    filter_b,
    sheet_from_record_id,
)
from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.services.komisi_service import CommissionService
from src.core.exceptions import GatewayError
from src.services.mutation_audit import run_mutation_with_audit, MutationAuditError


router = APIRouter(prefix="/commission", tags=["Commission"])
service = CommissionService()


@router.get("/")
def list_commission(
    sheet_name: str | None = None,
    sub_agent: str | None = None,
    session: Session = Depends(require_permission("komisi.read")),
):
    if sheet_name:
        assert_b_sheet(session, sheet_name)
        return service.calculate(sheet_name, sub_agent=sub_agent)

    sheets = service.adapter.client.request("LIST_SHEETS", "", source="B") or []
    allowed = filter_b(session, [str(s) for s in sheets if str(s).strip()])
    out: list[dict[str, Any]] = []
    for sheet in allowed:
        out.extend(service.calculate(sheet, sub_agent=sub_agent))
    return out


@router.get("/{record_id}")
def get_commission(
    record_id: str,
    session: Session = Depends(require_permission("komisi.read")),
):
    assert_b_sheet(session, sheet_from_record_id(record_id))
    try:
        return service.get_commission(record_id)
    except (KeyError, ValueError) as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/{record_id}/pay")
def pay_commission(
    record_id: str,
    data: dict[str, Any],
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session: Session = Depends(require_permission("komisi.create")),
):
    assert_b_sheet(session, sheet_from_record_id(record_id))
    try:
        result = run_mutation_with_audit(
            lambda: service.pay_commission(record_id, data.get("amount")),
            user_id=session.user_id,
            entity_type="komisi",
            entity_id=record_id,
            action="CommissionPaid",
            request_id=x_request_id,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except GatewayError as exc:
        raise HTTPException(502, str(exc)) from exc
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc

    return {
        "ok": True,
        "message": "Pencairan komisi tercatat pada kolom Komisi Cair Spreadsheet B + audit log.",
        "data": result,
    }


@router.post("/")
def create_commission(
    data: dict[str, Any],
    session: Session = Depends(require_permission("komisi.create")),
):
    raise HTTPException(
        409,
        "Komisi tidak dapat dibuat langsung; komisi dihitung otomatis dari transaksi eligible di Spreadsheet B.",
    )


@router.put("/{record_id}")
def update_commission(
    record_id: str,
    data: dict[str, Any],
    session: Session = Depends(require_permission("komisi.update")),
):
    raise HTTPException(409, "UPDATE komisi langsung dilarang; gunakan workflow komisi.")


@router.delete("/{record_id}")
def delete_commission(
    record_id: str,
    session: Session = Depends(require_permission("komisi.cancel")),
):
    raise HTTPException(409, "DELETE komisi dilarang; gunakan cancel/adjustment sesuai business logic.")