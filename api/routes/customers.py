# /home/nitesane98/Documents/Sistadim-ERP/api/routes/customers.py
"""Customer routes — memakai session/JWT + permission canonical.

[FIX P0-08] Header X-User-ID TIDAK lagi dipercaya sebagai credential.
Identitas aktor diambil dari session server yang tervalidasi.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.services.customer_service import CustomerService


router = APIRouter(prefix="/customers", tags=["Customers"])
customer_service = CustomerService()


@router.get("/")
def list_customers(
    session: Session = Depends(require_permission("customers.read")),
) -> list[dict[str, Any]]:
    """Mengambil seluruh customer."""
    del session
    return customer_service.list_customers()


@router.get("/active")
def list_active_customers(
    session: Session = Depends(require_permission("customers.read")),
) -> list[dict[str, Any]]:
    """Mengambil seluruh customer aktif."""
    del session
    return customer_service.list_active_customers()


@router.get("/inactive")
def list_inactive_customers(
    session: Session = Depends(require_permission("customers.read")),
) -> list[dict[str, Any]]:
    """Mengambil seluruh customer nonaktif."""
    del session
    return customer_service.list_inactive_customers()


@router.get("/by-name")
def get_customer_by_name(
    nama_customer: str = Query(...),
    session: Session = Depends(require_permission("customers.read")),
) -> dict[str, Any] | None:
    """Mengambil customer berdasarkan nama."""
    del session
    return customer_service.get_customer_by_name(nama_customer)


@router.get("/{customer_id}")
def get_customer(
    customer_id: str,
    session: Session = Depends(require_permission("customers.read")),
) -> dict[str, Any]:
    """Mengambil customer berdasarkan customer_id."""
    del session
    return customer_service.get_customer(customer_id)


@router.post("/")
def create_customer(
    data: dict[str, Any] = Body(...),
    session: Session = Depends(require_permission("customers.create")),
) -> dict[str, Any]:
    """Membuat customer baru."""
    del session
    try:
        return customer_service.create_customer(data)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/{customer_id}")
def update_customer(
    customer_id: str,
    data: dict[str, Any] = Body(...),
    session: Session = Depends(require_permission("customers.update")),
) -> dict[str, Any]:
    """Memperbarui customer."""
    del session
    try:
        return customer_service.update_customer(
            customer_id=customer_id,
            data=data,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{customer_id}")
def delete_customer(
    customer_id: str,
    session: Session = Depends(require_permission("customers.delete")),
) -> dict[str, str]:
    """Menghapus customer."""
    del session
    try:
        customer_service.delete_customer(customer_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "status": "SUCCESS",
        "message": f"Customer '{customer_id}' berhasil dihapus.",
    }