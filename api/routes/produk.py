# /home/nitesane98/Documents/Sistadim-ERP/api/routes/produk.py
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.services.produk_service import ProductService


router = APIRouter(prefix="/products", tags=["Products"])
product_service = ProductService()


@router.get("/")
def list_products(session: Session = Depends(require_permission("produk.read"))) -> list[dict[str, Any]]:
    del session
    return product_service.list_products()


@router.get("/active")
def list_active_products(session: Session = Depends(require_permission("produk.read"))) -> list[dict[str, Any]]:
    del session
    return product_service.list_active_products()


@router.get("/inactive")
def list_inactive_products(session: Session = Depends(require_permission("produk.read"))) -> list[dict[str, Any]]:
    del session
    return product_service.list_inactive_products()


@router.get("/by-name")
def get_product_by_name(nama_product: str = Query(...), session: Session = Depends(require_permission("produk.read"))) -> dict[str, Any] | None:
    del session
    return product_service.get_product_by_name(nama_product)


@router.get("/by-unit")
def get_products_by_unit(satuan: str = Query(...), session: Session = Depends(require_permission("produk.read"))) -> list[dict[str, Any]]:
    del session
    return product_service.list_products_by_unit(satuan)


@router.get("/by-type")
def get_products_by_type(type_product: str = Query(...), session: Session = Depends(require_permission("produk.read"))) -> list[dict[str, Any]]:
    del session
    return product_service.list_products_by_type(type_product)


@router.get("/{product_id}")
def get_product(product_id: str, session: Session = Depends(require_permission("produk.read"))) -> dict[str, Any]:
    del session
    return product_service.get_product(product_id)


@router.post("/")
def create_product(data: dict[str, Any] = Body(...), session: Session = Depends(require_permission("produk.create"))) -> dict[str, Any]:
    del session
    try:
        return product_service.create_product(data)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/{product_id}")
def update_product(product_id: str, data: dict[str, Any] = Body(...), session: Session = Depends(require_permission("produk.update"))) -> dict[str, Any]:
    del session
    try:
        return product_service.update_product(product_id=product_id, data=data)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{product_id}")
def delete_product(product_id: str, session: Session = Depends(require_permission("produk.disable"))) -> dict[str, str]:
    del session
    try:
        product_service.delete_product(product_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "SUCCESS", "message": f"Product '{product_id}' berhasil dihapus."}