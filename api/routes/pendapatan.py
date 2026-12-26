# /home/nitesane98/Documents/Sistadim-ERP/api/routes/pendapatan.py
from fastapi import APIRouter, Depends, HTTPException

from api.dependencies.scope import assert_b_sheet, filter_b
from src.auth.dependencies import require_permission
from src.auth.session import Session
# [FIX C-05] Modul aktual adalah `pendapatan_report`, bukan `penerimaan_report`.
from src.reports.pendapatan_report import ReceivableReport


router = APIRouter(prefix="/receivable", tags=["Receivable"])
_report = ReceivableReport()


@router.get("/")
def list_receivable(session: Session = Depends(require_permission("invoice.read"))):
    sheets = _report.service.invoice.list_sheets()
    allowed = filter_b(session, sheets)
    return [_report.service.summary(sheet) for sheet in allowed]


@router.get("/unpaid")
def unpaid(session: Session = Depends(require_permission("invoice.read"))):
    return _report.unpaid_list()


@router.get("/due-today")
def due_today(session: Session = Depends(require_permission("invoice.read"))):
    return _report.due_today()


@router.get("/overview")
def overview(session: Session = Depends(require_permission("invoice.read"))):
    all_sheets = _report.service.invoice.list_sheets()
    allowed = filter_b(session, all_sheets)

    total_outstanding = 0.0
    total_invoice = 0.0
    total_payment = 0.0
    total_invoices = 0
    per_sheet: list[dict] = []
    partial = False

    for sheet in allowed:
        try:
            summary = _report.service.summary(sheet)
        except Exception:
            partial = True
            summary = {
                "sheet": sheet,
                "invoice_count": 0,
                "invoice_total": 0.0,
                "payment_total": 0.0,
                "outstanding": 0.0,
            }
        per_sheet.append(summary)
        total_outstanding += float(summary.get("outstanding") or 0)
        total_invoice += float(summary.get("invoice_total") or 0)
        total_payment += float(summary.get("payment_total") or 0)
        total_invoices += int(summary.get("invoice_count") or 0)

    per_sheet.sort(key=lambda s: float(s.get("outstanding") or 0), reverse=True)

    return {
        "ok": True,
        "message": "Ringkasan piutang sesuai scope role.",
        "data": {
            "scope": {
                "sheet_count": len(allowed),
                "sheet_total": len(all_sheets),
                "scoped": len(allowed) != len(all_sheets),
                "sheets": allowed,
            },
            "outstanding_total": total_outstanding,
            "invoice_total": total_invoice,
            "payment_total": total_payment,
            "invoice_count": total_invoices,
            "partial": partial,
            "per_sheet": per_sheet,
        },
    }


@router.get("/{sheet}")
def receivable_sheet(sheet: str, session: Session = Depends(require_permission("invoice.read"))):
    assert_b_sheet(session, sheet)
    try:
        return _report.service.summary(sheet)
    except (KeyError, ValueError) as exc:
        raise HTTPException(404, str(exc)) from exc