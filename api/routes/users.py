# /home/nitesane98/Documents/Sistadim-ERP/api/routes/users.py
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query

from src.database.exceptions import DatabaseValidationError, DuplicateRecordError
from src.auth.dependencies import require_permission
from src.services.mutation_audit import run_mutation_with_audit, MutationAuditError
from src.services.user_service import UserService


router = APIRouter(prefix="/users", tags=["Users"])
service = UserService()

_DASHBOARD_USER_FIELDS = {
    "user_id", "username", "nama", "jabatan", "nomor_whatsapp",
    "role_id", "status", "created_at", "updated_at",
}


@router.get("/")
def list_users(session=Depends(require_permission("users.read"))):
    return [
        {key: value for key, value in row.items() if key in _DASHBOARD_USER_FIELDS}
        for row in service.list_users()
    ]


@router.get("/active")
def list_active_users(session=Depends(require_permission("users.read"))):
    return service.list_active_users()


@router.get("/inactive")
def list_inactive_users(session=Depends(require_permission("users.read"))):
    return service.list_inactive_users()


@router.get("/pending")
def list_pending_users(session=Depends(require_permission("users.read"))):
    return service.list_pending_users()


@router.get("/by-username")
def get_user_by_username(
    username: str = Query(...),
    session=Depends(require_permission("users.read")),
):
    return service.get_user_by_username(username)


@router.get("/by-whatsapp")
def get_user_by_whatsapp(
    nomor_whatsapp: str = Query(...),
    session=Depends(require_permission("users.read")),
):
    return service.get_user_by_whatsapp(nomor_whatsapp)


@router.get("/by-role")
def get_users_by_role(
    role_id: str = Query(...),
    session=Depends(require_permission("users.read")),
):
    return service.get_users_by_role(role_id)


@router.get("/{user_id}")
def get_user(user_id: str, session=Depends(require_permission("users.read"))):
    return service.get_user(user_id)


@router.post("/")
def create_user(
    data: dict[str, Any] = Body(...),
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("users.create")),
):
    try:
        return run_mutation_with_audit(
            lambda: service.create_user(data),
            user_id=session.user_id,
            entity_type="user",
            entity_id=str(data.get("user_id") or ""),
            action="CREATE",
            request_id=x_request_id,
        )
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc


@router.put("/{user_id}")
def update_user(
    user_id: str,
    data: dict[str, Any] = Body(...),
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("users.update")),
):
    try:
        before = service.get_user(user_id)
        return run_mutation_with_audit(
            lambda: service.update_user(user_id=user_id, data=data),
            user_id=session.user_id,
            entity_type="user",
            entity_id=user_id,
            action="UPDATE",
            before_data=before,
            request_id=x_request_id,
        )
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc


@router.post("/{user_id}/approve")
def approve_user(
    user_id: str,
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("users.update")),
):
    try:
        before = service.get_user(user_id)
        result = run_mutation_with_audit(
            lambda: service.approve_user(user_id, actor_user_id=session.user_id),
            user_id=session.user_id,
            entity_type="user",
            entity_id=user_id,
            action="APPROVE",
            before_data=before,
            request_id=x_request_id,
        )
        return {"ok": True, "message": "User disetujui dan aktif.", "data": result}
    except DuplicateRecordError as exc:
        raise HTTPException(404, str(exc)) from exc
    except DatabaseValidationError as exc:
        raise HTTPException(409, str(exc)) from exc
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc


@router.delete("/{user_id}")
def delete_user(
    user_id: str,
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session=Depends(require_permission("users.disable")),
):
    try:
        before = service.get_user(user_id)
        run_mutation_with_audit(
            lambda: service.delete_user(user_id),
            user_id=session.user_id,
            entity_type="user",
            entity_id=user_id,
            action="DELETE",
            before_data=before,
            request_id=x_request_id,
        )
        return {
            "ok": True,
            "message": "User berhasil dinonaktifkan.",
            "data": {"user_id": user_id, "status": "NONAKTIF"},
        }
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc