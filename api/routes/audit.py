# /home/nitesane98/Documents/Sistadim-ERP/api/routes/audit.py
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.services.audit_service import AuditService


router = APIRouter(prefix="/audit", tags=["Audit"])

# Permission canonical audit_log.* dipakai route ini. Pemberian/penyambungan
# hak ke role dilakukan pada data permission (dB_permission/dB_role_permission)
# sebagai langkah deployment, bukan hardcode di kode.

_service = AuditService()


@router.get("/")
def list_audit(
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(require_permission("audit_log.read")),
):
    """Daftar audit log (terbaru dulu)."""
    return {
        "ok": True,
        "message": "Audit log tersedia.",
        "data": {"records": _service.list(limit=limit)},
    }


@router.get("/owner/{user_id}")
def audit_by_user(
    user_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(require_permission("audit_log.read")),
):
    """Audit log milik seorang user_id."""
    return {
        "ok": True,
        "message": "Audit log user tersedia.",
        "data": {"user_id": user_id, "records": _service.by_user(user_id, limit=limit)},
    }


@router.get("/{audit_id}")
def get_audit(
    audit_id: str,
    session: Session = Depends(require_permission("audit_log.read")),
):
    """Satu entri audit log berdasarkan audit_id."""
    try:
        record = _service.get(audit_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Audit lookup gagal: {exc}") from exc
    if not record:
        raise HTTPException(status_code=404, detail=f"Audit record tidak ditemukan: {audit_id}")
    return {
        "ok": True,
        "message": "Audit record tersedia.",
        "data": {"record": record},
    }


@router.post("/events")
def create_event(
    data: dict[str, Any] = Body(...),
    session: Session = Depends(require_permission("audit_log.create")),
):
    """Catat event audit ke dB_audit_log (persisten, fail-closed).

    Identitas aktor selalu diambil dari session server yang tervalidasi;
    header X-User-ID tidak dipercaya sebagai credential. Dilindungi
    permission audit_log.create.
    """
    event_type = str(data.get("event_type", "ACTION")).strip()
    action = str(data.get("action", "")).strip()
    if not event_type or not action:
        raise HTTPException(
            status_code=422,
            detail="event_type dan action wajib diisi.",
        )

    try:
        record = AuditService().record(
            request_id=str(data.get("request_id") or "").strip(),
            user_id=session.user_id,
            entity_type=event_type,
            entity_id=str(data.get("entity_id") or "").strip(),
            action=action,
            before_data=data.get("before_data") or {},
            after_data=data.get("after_data") or {},
            reason=str(data.get("reason") or "").strip(),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Audit event gagal dicatat: {exc}",
        ) from exc

    return {
        "ok": True,
        "message": "Audit event tercatat.",
        "data": {
            "audit_id": (
                record.get("audit_id")
                if isinstance(record, dict)
                else str(record)
            ),
            "user_id": session.user_id,
            "event_type": event_type,
            "action": action,
        },
    }