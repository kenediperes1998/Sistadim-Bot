# /home/nitesane98/Documents/Sistadim-ERP/api/routes/pengiriman.py
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query

from api.dependencies.scope import assert_c_sheet, operational_sheet
from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.services.pengiriman_service import DeliveryService
from src.core.exceptions import BusinessRuleError
from src.services.mutation_audit import run_mutation_with_audit, MutationAuditError


router = APIRouter(prefix="/delivery", tags=["Delivery"])
service = DeliveryService()


@router.post("/input", status_code=201)
def create_delivery_input(
    data: dict[str, Any] = Body(...),
    session: Session = Depends(require_permission("pengiriman.create")),
):
    try:
        service.validate_create(data)
    except BusinessRuleError as exc:
        raise HTTPException(422, str(exc)) from exc
    raise HTTPException(
        409,
        "CREATE delivery diblokir: Spreadsheet C ber-policy R (RULE 07/08). "
        "Transaksi operasional dicatat di blok C dan tidak boleh ditulis generik oleh ERP.",
    )


@router.get("/cctv")
def list_cctv_candidates(
    tanggal_pengiriman: str | None = Query(default=None),
    status_verifikasi: str | None = Query(default=None),
    nomor_mobil: str | None = Query(default=None),
    session: Session = Depends(require_permission("pengiriman.verify")),
):
    """[FIX C-03] Sebelumnya `status_verifikasi` dikirim sebagai argumen
    `shift` ke `CDeliveryAdapter.get_delivery(date, shift)` — menyebabkan
    sheet tidak ditemukan. Sekarang endpoint meng-iterasi seluruh shift
    yang tersedia untuk tanggal tersebut, lalu memfilter hasilnya
    berdasarkan `status_verifikasi` dan `nomor_mobil`.
    """
    if not tanggal_pengiriman:
        return []

    day = str(tanggal_pengiriman).strip().zfill(2)
    all_sheets = service.adapter.sheets()
    selected = [
        s for s in all_sheets
        if str(s).strip().split(" ", 1)[0].zfill(2) == day
    ]

    out: list[dict[str, Any]] = []
    status_filter = str(status_verifikasi or "").strip().upper()
    mobil_filter = str(nomor_mobil or "").strip()

    for sheet in selected:
        parts = str(sheet).split(" ", 1)
        if len(parts) != 2:
            continue
        assert_c_sheet(session, sheet)
        try:
            data = service.adapter.get_delivery(parts[0], parts[1])
        except Exception:
            continue
        for row in (data.get("rows") or []):
            if status_filter:
                row_status = str(
                    row.get("status_verifikasi_cctv") or ""
                ).strip().upper()
                if row_status != status_filter:
                    continue
            if mobil_filter:
                row_mobil = str(row.get("mobil") or "").strip()
                if row_mobil != mobil_filter:
                    continue
            out.append(row)
    return out


@router.get("/{delivery_id}/cctv")
def get_cctv_delivery(
    delivery_id: str,
    session: Session = Depends(require_permission("pengiriman.verify")),
):
    sheet_part = str(delivery_id).rsplit(":", 1)[0].strip() if ":" in str(delivery_id) else ""
    if sheet_part:
        assert_c_sheet(session, sheet_part)
    try:
        return {
            "ok": True,
            "message": "Delivery dari Spreadsheet C (silakan jalankan cctv-verification untuk perbandingan).",
            "data": service.locate_delivery(delivery_id),
        }
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/{delivery_id}/cctv-verification")
def save_cctv_verification(
    delivery_id: str,
    data: dict[str, Any] = Body(...),
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session: Session = Depends(require_permission("pengiriman.verify")),
):
    sheet_part = str(delivery_id).rsplit(":", 1)[0].strip() if ":" in str(delivery_id) else ""
    if sheet_part:
        assert_c_sheet(session, sheet_part)
    try:
        result = run_mutation_with_audit(
            lambda: service.validate_cctv(delivery_id, data),
            user_id=session.user_id,
            entity_type="cctv_validation",
            entity_id=delivery_id,
            action="CCTVValidation",
            request_id=x_request_id,
        )
    except BusinessRuleError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc
    return {
        "ok": True,
        "message": "Validasi CCTV dibandingkan sistem dengan delivery (MATCH/MISMATCH) dan dicatat di audit log.",
        "data": result,
    }


@router.get("/")
def list_delivery(
    date: str | None = Query(default=None),
    shift: str | None = Query(default=None),
    session: Session = Depends(require_permission("pengiriman.read")),
):
    if not date or not shift:
        raise HTTPException(400, "date dan shift wajib diisi.")
    sheet = operational_sheet(date, shift)
    assert_c_sheet(session, sheet)
    return service.get_delivery(date, shift)


@router.get("/{record_id}")
def get_delivery(
    record_id: str,
    session: Session = Depends(require_permission("pengiriman.read")),
):
    sheet_part = str(record_id).rsplit(":", 1)[0].strip() if ":" in str(record_id) else ""
    if sheet_part:
        assert_c_sheet(session, sheet_part)
    try:
        return service.locate_delivery(record_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/")
def create_delivery(
    data: dict[str, Any] = Body(...),
    session: Session = Depends(require_permission("pengiriman.create")),
):
    try:
        service.validate_create(data)
    except BusinessRuleError as exc:
        raise HTTPException(422, str(exc)) from exc
    raise HTTPException(
        409,
        "CREATE delivery diblokir: Spreadsheet C ber-policy R (RULE 07/08). "
        "Transaksi operasional dicatat di blok C dan tidak boleh ditulis generik oleh ERP.",
    )


@router.put("/{record_id}")
def update_delivery(
    record_id: str,
    data: dict[str, Any] = Body(...),
    session: Session = Depends(require_permission("pengiriman.update")),
):
    raise HTTPException(
        409,
        "UPDATE delivery langsung dilarang; gunakan workflow delivery/reversal sesuai business logic.",
    )


@router.delete("/{record_id}")
def delete_delivery(
    record_id: str,
    session: Session = Depends(require_permission("pengiriman.cancel")),
):
    raise HTTPException(409, "DELETE delivery dilarang; gunakan cancel sesuai business logic.")