# /home/nitesane98/Documents/Sistadim-ERP/api/routes/penjualan.py
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from api.dependencies.scope import assert_b_sheet, filter_b
from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.services.penjualan_service import PenjualanService


router = APIRouter(prefix="/penjualan", tags=["Penjualan"])

# [FIX A.3-01] Routing-only fields (bukan kolom DB). `agen` bukan
# routing-only — ia adalah ALIAS yang dinormalkan ke `nama_agen` di
# service. Lihat `_payload_from_body`.
_ROUTING_ONLY_FIELDS: frozenset[str] = frozenset({
    "worksheet_name",
    "sheet_name",
})

# [FIX A.3-01] Nama field yang dapat dipakai sebagai routing key agen.
_WORKSHEET_KEY_CANDIDATES: tuple[str, ...] = (
    "worksheet_name",
    "sheet_name",
    "nama_agen",
    "agen",
)


def _service(worksheet_name: str | None = None) -> PenjualanService:
    return PenjualanService(worksheet_name=worksheet_name)


def _scope(scope_type, scope_key, scope_value):
    values = (
        str(scope_type or "").strip(),
        str(scope_key or "").strip(),
        str(scope_value or "").strip(),
    )
    if not any(values):
        return None
    if not all(values):
        raise HTTPException(
            400,
            detail="scope_type, scope_key, dan scope_value harus diisi lengkap.",
        )
    return {"scope_type": values[0], "scope_key": values[1], "scope_value": values[2]}


def _scope_resolver(request: Request, session: Session):
    del session
    return _scope(
        request.query_params.get("scope_type"),
        request.query_params.get("scope_key"),
        request.query_params.get("scope_value"),
    )


def _worksheet_name(value: str | None) -> str:
    name = str(value or "").strip()
    if not name:
        raise HTTPException(400, "worksheet_name/agen wajib diisi.")
    return name


def _worksheet_name_from_body(data: dict[str, Any]) -> str:
    for key in _WORKSHEET_KEY_CANDIDATES:
        value = data.get(key)
        if value not in (None, ""):
            return _worksheet_name(value)
    raise HTTPException(400, "worksheet_name/nama_agen/agen wajib diisi.")


def _payload_from_body(data: dict[str, Any]) -> dict[str, Any]:
    """[FIX A.3-01] Buang field routing-only dan normalkan alias `agen`.

    Sebelumnya `agen` (alias) dibiarkan lolos ke repository sehingga
    SQL menulis ke kolom yang tidak ada (`column "agen" does not exist`).
    Sekarang: `agen` dinormalkan ke `nama_agen`; field routing murni
    (`worksheet_name`, `sheet_name`) dibuang.
    """
    if not isinstance(data, dict):
        return {}
    payload = {k: v for k, v in data.items() if k not in _ROUTING_ONLY_FIELDS}
    if "agen" in payload and "nama_agen" not in payload:
        payload["nama_agen"] = payload.pop("agen")
    return payload


@router.get("/")
def list_penjualan(
    worksheet_name: str | None = None,
    scope_type: str | None = Query(default=None),
    scope_key: str | None = Query(default=None),
    scope_value: str | None = Query(default=None),
    session: Session = Depends(
        require_permission("penjualan.read", scope_resolver=_scope_resolver)
    ),
):
    if worksheet_name:
        sheet = _worksheet_name(worksheet_name)
        assert_b_sheet(session, sheet)
        return _service(sheet).list()

    from src.adapters.spreadsheet_b.transaksi import BSheetDiscovery
    sheets = BSheetDiscovery().sheets()
    allowed = filter_b(session, sheets)
    out: list[dict[str, Any]] = []
    for sheet in allowed:
        out.extend(_service(sheet).list())
    return out


@router.get("/{record_id}")
def get_penjualan(
    record_id: str,
    worksheet_name: str | None = None,
    scope_type: str | None = Query(default=None),
    scope_key: str | None = Query(default=None),
    scope_value: str | None = Query(default=None),
    session: Session = Depends(
        require_permission("penjualan.read", scope_resolver=_scope_resolver)
    ),
):
    sheet = _worksheet_name(worksheet_name)
    assert_b_sheet(session, sheet)
    return _service(sheet).get(record_id)


@router.post("/")
def create_penjualan(
    data: dict[str, Any] = Body(...),
    session: Session = Depends(
        require_permission("penjualan.create", scope_resolver=_scope_resolver)
    ),
):
    sheet = _worksheet_name_from_body(data)
    assert_b_sheet(session, sheet)
    return _service(sheet).create(_payload_from_body(data))


@router.put("/{record_id}")
def update_penjualan(
    record_id: str,
    data: dict[str, Any] = Body(...),
    session: Session = Depends(
        require_permission("penjualan.update", scope_resolver=_scope_resolver)
    ),
):
    if not isinstance(data, dict) or not data:
        raise HTTPException(
            400, detail="Data update penjualan tidak boleh kosong."
        )
    sheet = _worksheet_name_from_body(data)
    assert_b_sheet(session, sheet)
    return _service(sheet).update(record_id, _payload_from_body(data))


@router.delete("/{record_id}")
def delete_penjualan(
    record_id: str,
    worksheet_name: str | None = None,
    scope_type: str | None = Query(default=None),
    scope_key: str | None = Query(default=None),
    scope_value: str | None = Query(default=None),
    session: Session = Depends(
        require_permission("penjualan.update", scope_resolver=_scope_resolver)
    ),
):
    sheet = _worksheet_name(worksheet_name)
    assert_b_sheet(session, sheet)
    return _service(sheet).delete(record_id)