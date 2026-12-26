# /home/nitesane98/Documents/Sistadim-ERP/api/routes/invoice.py
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import HTMLResponse, Response

from api.dependencies.scope import assert_b_sheet, filter_b
from src.auth.dependencies import require_permission
from src.auth.session import Session
from src.services.invoice_service import InvoiceService
from src.core.exceptions import BusinessRuleError, GatewayError
from src.services.mutation_audit import run_mutation_with_audit, MutationAuditError
from src.reports.invoice_report import InvoiceReport, INVOICE_COLOR_MAP


router = APIRouter(prefix="/invoice", tags=["Invoice"])
service = InvoiceService()


# Media type Excel OpenXML (untuk file .xlsx).
_XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


@router.get("/")
def list_invoice(
    sheet_name: str | None = None,
    sub_agent: str | None = None,
    session: Session = Depends(require_permission("invoice.read")),
):
    if sheet_name:
        assert_b_sheet(session, sheet_name)
        return service.list_invoices(sheet_name, sub_agent=sub_agent)

    sheets = filter_b(session, service.list_sheets())
    out: list[dict[str, Any]] = []
    for sheet in sheets:
        out.extend(service.list_invoices(sheet, sub_agent=sub_agent))
    return out

def _color_selection_html(
    sheet_name: str,
    batch_index: int | None,
    sub_agent: str | None = None,
) -> str:
    options = InvoiceReport.color_options()
    batch_note = f" · Batch {batch_index}" if batch_index else ""
    sub_qs = (
        f"&sub_agent={quote(sub_agent, safe='')}" if sub_agent else ""
    )
    items = "\n".join(
        (
            f'<li><a href="?color={opt["key"]}{sub_qs}">'
            f'<strong>{opt["label"]}</strong> — {opt["company"]}'
            f'<br><small>BANK BCA {opt["bank_account"]}</small>'
            f'</a></li>'
        )
        for opt in options
    )
    return f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pilih Warna Invoice</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif;
         padding: 24px; max-width: 480px; margin: auto;
         background: #fafafa; color: #111; }}
  h2 {{ margin-top: 0; }}
  p  {{ color: #444; }}
  ul {{ list-style: none; padding: 0; }}
  li {{ margin: 12px 0; }}
  a  {{ display: block; padding: 14px 16px; background: #ffffff;
        border: 1px solid #e0e0e0; border-radius: 8px;
        text-decoration: none; color: #111;
        transition: background 0.15s ease; }}
  a:hover {{ background: #f0f0f0; }}
  small {{ color: #555; }}
</style>
</head>
<body>
<h2>Pilih Warna Invoice</h2>
<p>File: <strong>{sheet_name}</strong>{batch_note}</p>
<ul>
{items}
</ul>
</body>
</html>"""

# /home/nitesane98/Documents/Sistadim-ERP/api/routes/invoice.py
# 1) Tambah fungsi di module level (di bawah _color_selection_html)

def _color_selection_range_html(
    sheet_name: str,
    start_date: str,
    end_date: str,
    sub_agent: str | None = None,
) -> str:
    """[CATATAN-5] Halaman pilihan warna untuk range export.

    Mengikuti pola `_color_selection_html` yang sudah dipakai endpoint
    batch. Parameter `sub_agent` dipertahankan sebagai query agar
    setelah memilih warna, endpoint tetap memfilter ke satu customer.
    """
    options = InvoiceReport.color_options()
    sub_qs = (
        f"&sub_agent={quote(sub_agent, safe='')}" if sub_agent else ""
    )
    items = "\n".join(
        (
            f'<li><a href="?color={opt["key"]}{sub_qs}">'
            f'<strong>{opt["label"]}</strong> — {opt["company"]}'
            f'<br><small>BANK BCA {opt["bank_account"]}</small>'
            f'</a></li>'
        )
        for opt in options
    )
    sub_note = f" · {sub_agent}" if sub_agent else ""
    return f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pilih Warna Invoice</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif;
         padding: 24px; max-width: 480px; margin: auto;
         background: #fafafa; color: #111; }}
  h2 {{ margin-top: 0; }}
  p  {{ color: #444; }}
  ul {{ list-style: none; padding: 0; }}
  li {{ margin: 12px 0; }}
  a  {{ display: block; padding: 14px 16px; background: #ffffff;
        border: 1px solid #e0e0e0; border-radius: 8px;
        text-decoration: none; color: #111;
        transition: background 0.15s ease; }}
  a:hover {{ background: #f0f0f0; }}
  small {{ color: #555; }}
</style>
</head>
<body>
<h2>Pilih Warna Invoice</h2>
<p>File: <strong>{sheet_name}</strong> · {start_date} s/d {end_date}{sub_note}</p>
<ul>
{items}
</ul>
</body>
</html>"""


def _export_invoice_xlsx_response(
    sheet_name: str,
    *,
    batch_index: int | None = None,
    color: str | None = None,
    sub_agent: str | None = None,
) -> Response:
    """Bangun Response Excel invoice untuk sheet/batch tertentu.

    [FIX-INVOICE-COLOR] Bila `color` tidak di-set, kembalikan halaman HTML
    pemilihan warna (skenario_invoice.txt bagian a). Bila `color` valid,
    hasilkan file Excel dengan note bank sesuai warna terpilih. Warna
    tidak dikenal → fallback ke Hijau (lihat `InvoiceReport.resolve_color`).
    """
    target = str(sheet_name or "").strip()
    if not target:
        raise HTTPException(status_code=422, detail="sheet_name wajib diisi.")

    if batch_index is not None:
        try:
            batch_index = int(batch_index)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail="batch_index wajib berupa angka positif.",
            ) from exc
        if batch_index < 1:
            raise HTTPException(
                status_code=422,
                detail="batch_index wajib berupa angka positif.",
            )

    try:
        available = service.list_sheets()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail=f"Ledger Spreadsheet B tidak dapat diakses: {exc}",
        ) from exc
    
    _norm_target = target.strip().lower()
    matched_sheet: str | None = next(
        (
            str(_s) for _s in available
            if str(_s).strip().lower() == _norm_target
        ),
        None,
    )
    if matched_sheet is None:
        raise HTTPException(
            status_code=404,
            detail="Sheet '{}' tidak ditemukan.".format(target),
        )

    if not color:
        return HTMLResponse(
            content=_color_selection_html(
                target, batch_index, sub_agent=sub_agent,
            ),
            headers={"Cache-Control": "no-store"},
        )
    
    report = InvoiceReport()
    try:
        content = report.export_excel_range(
            sheet_name=matched_sheet,
            start_date=start_date,
            end_date=end_date,
            sub_agent=sub_agent,
            color=color,
        )
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    safe_name = "".join(
        c if (c.isalnum() or c in "-_") else "_" for c in target
    ) or "invoice"

    if batch_index is None:
        filename = f"invoice_{safe_name}.xlsx"
    else:
        filename = f"invoice_{safe_name}_{batch_index:03d}.xlsx"

    return Response(
        content=content,
        media_type=_XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": (
                f"attachment; filename={filename}"
            ),
            "Cache-Control": "no-store",
        },
    )


@router.get("/xlsx/{sheet_name}/{batch_index}")
def export_invoice_xlsx_batch(
    sheet_name: str,
    batch_index: int,
    color: str | None = None,
    sub_agent: str | None = None,   
):
    return _export_invoice_xlsx_response(
        sheet_name,
        batch_index=batch_index,
        color=color,
        sub_agent=sub_agent,
    )

@router.get("/xlsx/{sheet_name}")
def export_invoice_xlsx(
    sheet_name: str,
    color: str | None = None,
    sub_agent: str | None = None,    
):
    return _export_invoice_xlsx_response(
        sheet_name, color=color, sub_agent=sub_agent,
    )

@router.get("/xlsx-range/{sheet_name}/{start_date}/{end_date}")
def export_invoice_xlsx_range(
    sheet_name: str,
    start_date: str,
    end_date: str,
    color: str | None = None,
    sub_agent: str | None = None,
):
    target = str(sheet_name or "").strip()
    if not target:
        raise HTTPException(
            status_code=422, detail="sheet_name wajib diisi."
        )

    from src.services import query_filter as _qf
    if (
        _qf.parse_date(start_date) is None
        or _qf.parse_date(end_date) is None
    ):
        raise HTTPException(
            status_code=422,
            detail="start_date/end_date harus berformat DD-MM-YYYY.",
        )

    try:
        available = service.list_sheets()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Ledger Spreadsheet B tidak dapat diakses: {}".format(
                exc
            ),
        ) from exc

    if target not in available:
        raise HTTPException(
            status_code=404,
            detail="Sheet '{}' tidak ditemukan.".format(target),
        )

    # [CATATAN-5] Pilihan warna dulu (konsisten dengan endpoint batch).
    if not color:
        return HTMLResponse(
            content=_color_selection_range_html(
                target, start_date, end_date, sub_agent=sub_agent,
            ),
            headers={"Cache-Control": "no-store"},
        )

    report = InvoiceReport()
    try:
        content = report.export_excel_range(
            sheet_name=target,
            start_date=start_date,
            end_date=end_date,
            sub_agent=sub_agent,
            color=color,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=404, detail=str(exc)
        ) from exc

    # [CATATAN-3] Filename per-customer bila sub_agent diisi.
    filename_src = str(sub_agent or target).strip() or "invoice"
    safe = "".join(
        c if (c.isalnum() or c in "-_") else "_" for c in filename_src
    ) or "invoice"
    filename = "invoice_{}_{}_{}.xlsx".format(
        safe, start_date, end_date
    )
    return Response(
        content=content,
        media_type=_XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": (
                "attachment; filename={}".format(filename)
            ),
            "Cache-Control": "no-store",
        },
    )

@router.get("/colors")
def list_invoice_colors():
    """[FIX-INVOICE-COLOR] Katalog warna invoice.

    Endpoint tambahan (read-only) untuk dashboard / integrasi yang
    butuh daftar warna dan note bank terkait.
    """
    return {
        "ok": True,
        "message": "Daftar warna invoice.",
        "data": {"colors": InvoiceReport.color_options()},
    }


@router.get("/{sheet_name}/{batch_index}")
def get_invoice(
    sheet_name: str,
    batch_index: int,
    sub_agent: str | None = None,
    session: Session = Depends(require_permission("invoice.read")),
):
    assert_b_sheet(session, sheet_name)
    try:
        return service.get_invoice(sheet_name, batch_index, sub_agent=sub_agent)
    except (KeyError, ValueError) as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/gate")
def invoice_gate(
    data: dict[str, Any],
    session: Session = Depends(require_permission("invoice.approve")),
):
    sheet_name = str(data.get("sheet_name") or "").strip()
    if sheet_name:
        assert_b_sheet(session, sheet_name)
    try:
        payload = {**data, "actor_user_id": session.user_id}
        return {
            "ok": True,
            "message": "Invoice Gate READY.",
            "data": service.enforce_gate(**payload),
        }
    except BusinessRuleError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/process")
def process_invoice(
    data: dict[str, Any],
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    session: Session = Depends(require_permission("invoice.approve")),
):
    sheet_name = str(data.get("sheet_name") or "").strip()
    assert_b_sheet(session, sheet_name)

    try:
        gate_payload = {**data, "actor_user_id": session.user_id}
        service.enforce_gate(**gate_payload)
    except BusinessRuleError as exc:
        raise HTTPException(409, str(exc)) from exc

    try:
        batch_index = int(data.get("batch_index") or 0)
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, "batch_index wajib berupa angka positif.") from exc
    if batch_index < 1:
        raise HTTPException(422, "batch_index wajib berupa angka positif.")

    try:
        result = run_mutation_with_audit(
            lambda: service.post_invoice(
                sheet_name,
                batch_index,
                sub_agent=data.get("sub_agent"),
                due_date=data.get("due_date"),
                due_note=data.get("due_note"),
            ),
            user_id=session.user_id,
            entity_type="invoice",
            entity_id=f"{sheet_name}:batch-{batch_index}",
            action="InvoiceProcessed",
            reason="Invoice Gate READY; batch diposting ke Spreadsheet B.",
            request_id=x_request_id,
        )
    except BusinessRuleError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (KeyError, ValueError) as exc:
        raise HTTPException(404, str(exc)) from exc
    except GatewayError as exc:
        raise HTTPException(502, str(exc)) from exc
    except MutationAuditError as exc:
        raise HTTPException(500, str(exc)) from exc

    return {
        "ok": True,
        "message": "Invoice diproses dan dicatat ke Spreadsheet B + audit log.",
        "data": result,
    }

# ============================================================
# [INVOICE-ENTITY] Endpoint untuk entitas editable
# ============================================================
from src.services.invoice_service import InvoiceEntityService  # noqa: E402
_entity_service = InvoiceEntityService()


@router.get("/entities")
def list_invoice_entities(
    state: str | None = None,
    agen: str | None = None,
    only_pending: bool = False,
    session: Session = Depends(require_permission("invoice.read")),
):
    """Daftar invoice entity (first-class). Filter by state/agen."""
    try:
        rows = _entity_service.list_entities(
            state=state, agen=agen, only_pending=only_pending,
        )
    except Exception as exc:
        raise HTTPException(500, f"Gagal memuat invoice: {exc}") from exc
    return {"ok": True, "message": "Daftar invoice.", "data": {"invoices": rows}}


@router.get("/entities/{invoice_id}")
def get_invoice_entity(
    invoice_id: str,
    session: Session = Depends(require_permission("invoice.read")),
):
    row = _entity_service.get_entity(invoice_id)
    if row is None:
        raise HTTPException(404, f"Invoice {invoice_id} tidak ditemukan.")
    return {"ok": True, "message": "Invoice.", "data": {"invoice": row}}


@router.get("/entities/{invoice_id}/history")
def get_invoice_history(
    invoice_id: str,
    session: Session = Depends(require_permission("invoice.read")),
):
    return {
        "ok": True, "message": "History invoice.",
        "data": {"history": _entity_service.list_history(invoice_id)},
    }


@router.put("/entities/{invoice_id}/dates")
def edit_invoice_dates(
    invoice_id: str,
    data: dict[str, Any],
    session: Session = Depends(require_permission("invoice.update")),
):
    try:
        result = _entity_service.edit_dates(
            invoice_id,
            new_start=data.get("tanggal_mulai"),
            new_end=data.get("tanggal_selesai"),
            reason=data.get("reason"),
            user_id=session.user_id,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True, "message": "Tanggal invoice diubah.", "data": {"invoice": result}}


@router.put("/entities/{invoice_id}/status")
def set_invoice_manual_status(
    invoice_id: str,
    data: dict[str, Any],
    session: Session = Depends(require_permission("invoice.update")),
):
    try:
        result = _entity_service.set_manual_status(
            invoice_id,
            new_status=data.get("status_pembayaran"),
            reason=data.get("reason"),
            user_id=session.user_id,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True, "message": "Status invoice di-override.", "data": {"invoice": result}}


@router.post("/entities/{invoice_id}/reset-auto")
def reset_invoice_auto(
    invoice_id: str,
    data: dict[str, Any],
    session: Session = Depends(require_permission("invoice.update")),
):
    try:
        result = _entity_service.reset_to_auto(
            invoice_id,
            reason=data.get("reason"),
            user_id=session.user_id,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True, "message": "Status invoice kembali ke AUTO.", "data": {"invoice": result}}


@router.post("/entities/{invoice_id}/confirm")
def confirm_invoice(
    invoice_id: str,
    data: dict[str, Any] = {},
    session: Session = Depends(require_permission("invoice.approve")),
):
    try:
        result = _entity_service.confirm(
            invoice_id,
            user_id=session.user_id,
            reason=data.get("reason", ""),
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True, "message": "Invoice CONFIRMED.", "data": {"invoice": result}}


@router.post("/entities/{invoice_id}/lock")
def lock_invoice(
    invoice_id: str,
    data: dict[str, Any] = {},
    session: Session = Depends(require_permission("invoice.approve")),
):
    try:
        result = _entity_service.lock(
            invoice_id,
            user_id=session.user_id,
            reason=data.get("reason", ""),
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True, "message": "Invoice LOCKED.", "data": {"invoice": result}}