# /home/nitesane98/Documents/Sistadim-ERP/api/routes/core_live.py
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException

from api.dependencies.scope import (
    assert_b_sheet,
    assert_c_sheet,
    filter_b,
    operational_sheet,
    scoped_b_sheets,
    scoped_c_sheets,
)
from src.auth.dependencies import current_session, require_permission
from src.auth.runtime import auth_service as _sessions, access_manager as _access
from src.adapters.spreadsheet_b.transaksi import (
    BInvoiceLedgerAdapter,
    BPaymentLedgerAdapter,
    BCommissionLedgerAdapter,
)
# [POINT A.5] `penerimaan_service` → `pendapatan_service`.
# Modul aktual: src/services/pendapatan_service.py (kelas ReceivableService).
from src.services.pendapatan_service import ReceivableService
from src.services.pengiriman_service import DeliveryService
from src.services.produksi_service import ProductionService
# [POINT A.5] `penerimaan_report` → `pendapatan_report`.
# Modul aktual: src/reports/pendapatan_report.py (alias ReceivableReport).
from src.reports.pendapatan_report import ReceivableReport
from src.config.settings import settings


_SENSITIVE_USER_FIELDS = {
    "password_hash",
    "failed_login_count",
    "locked_until",
    "internal_notes",
}


def _public_user(user: dict) -> dict:
    if not isinstance(user, dict):
        return {}
    return {k: v for k, v in user.items() if k not in _SENSITIVE_USER_FIELDS}


def _user_permissions(user_id: str) -> set[str]:
    try:
        return set(_access.authorization.permission_codes(user_id) or [])
    except Exception:
        return set()


_MODULES: dict[str, tuple[str, str]] = {
    "penjualan":  ("penjualan.read",  "B"),
    "production": ("produksi.read",   "C"),
    "delivery":   ("pengiriman.read", "C"),
    "invoice":    ("invoice.read",    "B"),
    "payment":    ("pembayaran.read", "B"),
    "commission": ("komisi.read",     "B"),
    "receivable": ("invoice.read",    "B"),
    "users":      ("users.read",      "A"),
    "reject":     ("riject.read",     "C"),
}


router = APIRouter()


@router.post("/auth/login", tags=["Auth"])
def login(data: dict = Body(...)):
    username = data.get("username", "")
    password = data.get("password", "")
    sender = data.get("sender")

    try:
        result = _sessions.login(username, password, sender)
    except PermissionError as exc:
        raise HTTPException(401, detail=str(exc)) from exc

    session = result["session"]
    return {
        "ok": True,
        "message": "Login berhasil.",
        "data": {
            "user": _public_user(result["user"]),
            "session_id": session.session_id,
            "access_token": session.token,
            "expires_at": session.expires_at,
        },
    }


@router.post("/auth/logout", tags=["Auth"])
def logout(session=Depends(current_session)):
    _sessions.logout(session.session_id)
    return {"ok": True, "message": "Logout berhasil.", "data": {"status": "LOGGED_OUT"}}


@router.post("/auth/logout-all", tags=["Auth"])
def logout_all(session=Depends(current_session)):
    revoked = _sessions.logout_all(session.user_id)
    return {
        "ok": True,
        "message": "Semua sesi berhasil direvoke.",
        "data": {"status": "LOGGED_OUT_ALL", "revoked": revoked},
    }


@router.get("/auth/me", tags=["Auth"])
def me(session=Depends(current_session)):
    return {
        "ok": True,
        "message": "Session aktif.",
        "data": {
            "user_id": session.user_id,
            "username": session.username,
            "role_id": session.role_id,
            "expires_at": session.expires_at,
        },
    }


@router.get("/dashboard/me", tags=["Dashboard"])
def dashboard_me(session=Depends(current_session)):
    permissions = _user_permissions(session.user_id)
    b_scope = scoped_b_sheets(session)
    c_scope = scoped_c_sheets(session)

    modules = {
        name: {"allowed": code in permissions, "permission": code, "source": source}
        for name, (code, source) in _MODULES.items()
    }

    return {
        "ok": True,
        "message": "Identitas & otorisasi dashboard.",
        "data": {
            "user_id": session.user_id,
            "username": session.username,
            "role_id": session.role_id,
            "permissions": sorted(permissions),
            "scope": {
                "b_scoped": b_scope is not None,
                "c_scoped": c_scope is not None,
                "b_sheets": sorted(b_scope) if b_scope is not None else None,
                "c_sheets": sorted(c_scope) if c_scope is not None else None,
            },
            "modules": modules,
        },
    }


@router.get("/dashboard/overview", tags=["Dashboard"])
def dashboard_overview(session=Depends(current_session)):
    permissions = _user_permissions(session.user_id)
    modules = {
        name: {"allowed": code in permissions, "permission": code, "source": source}
        for name, (code, source) in _MODULES.items()
    }

    data: dict = {
        "role_id": session.role_id,
        "permissions_count": len(permissions),
        "modules": modules,
    }

    if "invoice.read" in permissions:
        report = ReceivableReport()
        all_sheets = report.service.invoice.list_sheets()
        allowed = filter_b(session, all_sheets)

        total_outstanding = 0.0
        total_invoice = 0.0
        total_payment = 0.0
        total_count = 0
        per_sheet: list[dict] = []

        for sheet in allowed:
            summary = report.service.summary(sheet)
            per_sheet.append({
                "sheet": sheet,
                "invoice_count": int(summary.get("invoice_count") or 0),
                "invoice_total": float(summary.get("invoice_total") or 0),
                "payment_total": float(summary.get("payment_total") or 0),
                "outstanding": float(summary.get("outstanding") or 0),
            })
            total_outstanding += float(summary.get("outstanding") or 0)
            total_invoice += float(summary.get("invoice_total") or 0)
            total_payment += float(summary.get("payment_total") or 0)
            total_count += int(summary.get("invoice_count") or 0)

        per_sheet.sort(key=lambda r: (-r["outstanding"], r["sheet"]))

        data["receivable"] = {
            "outstanding_total": total_outstanding,
            "invoice_total": total_invoice,
            "payment_total": total_payment,
            "invoice_count": total_count,
            "sheet_count": len(allowed),
            "sheet_total": len(all_sheets),
            "scoped": len(allowed) != len(all_sheets),
            "sheets": allowed,
            "per_sheet": per_sheet,
        }

    return {
        "ok": True,
        "message": "Ringkasan dashboard sesuai role & scope.",
        "data": data,
    }


class InvoiceLive:
    def __init__(self):
        self.adapter = BInvoiceLedgerAdapter()

    def list(self, sheet=None):
        sheets = [sheet] if sheet else self.adapter.list_sheets()
        return [b for s in sheets for b in self.adapter.batches(s)]


@router.get("/invoice", tags=["Invoice"])
def invoices(sheet: str | None = None, session=Depends(require_permission("invoice.read"))):
    adapter = BInvoiceLedgerAdapter()
    if sheet:
        assert_b_sheet(session, sheet)
        return [b for b in adapter.batches(sheet)]
    allowed = filter_b(session, adapter.list_sheets())
    return [b for s in allowed for b in adapter.batches(s)]


@router.get("/payment", tags=["Payment"])
def payments(sheet: str | None = None, session=Depends(require_permission("pembayaran.read"))):
    adapter = BPaymentLedgerAdapter()
    if sheet:
        assert_b_sheet(session, sheet)
        sheets = [sheet]
    else:
        raw = adapter.client.request("LIST_SHEETS", "", source="B") or []
        sheets = filter_b(session, [str(s) for s in raw if str(s).strip()])
    return [p for s in sheets for p in adapter.payments(s)]


@router.get("/commission/{sheet}", tags=["Commission"])
def commission(sheet: str, session=Depends(require_permission("komisi.read"))):
    assert_b_sheet(session, sheet)
    return BCommissionLedgerAdapter().calculate(sheet)


@router.get("/receivable/{sheet}", tags=["Receivable"])
def receivable(sheet: str, session=Depends(require_permission("invoice.read"))):
    assert_b_sheet(session, sheet)
    return ReceivableService().summary(sheet)


@router.get("/delivery/{date}/{shift}", tags=["Delivery"])
def delivery(date: str, shift: str, session=Depends(require_permission("pengiriman.read"))):
    assert_c_sheet(session, operational_sheet(date, shift))
    return DeliveryService().get_delivery(date, shift)


@router.get("/production/{date}/{shift}", tags=["Production"])
def production(date: str, shift: str, session=Depends(require_permission("produksi.read"))):
    assert_c_sheet(session, operational_sheet(date, shift))
    return ProductionService().get_production(date, shift)


@router.get("/stock/{date}/{shift}", tags=["Stock"])
def stock(date: str, shift: str, session=Depends(require_permission("produksi.read"))):
    assert_c_sheet(session, operational_sheet(date, shift))
    return ProductionService().get_reconciliation(date, shift)


@router.get("/architecture", tags=["System"])
def architecture(session=Depends(current_session)):
    # [FIX-INTEGRASI-8] Sebelumnya "google_sheets_api_v4". Gateway aktif
    # saat ini adalah PostgreSQL (lihat src/database/gateways/singleton.py).
    # Google Sheets tetap ada tetapi hanya dipakai oleh modul sync.
    return {
        "spreadsheet_A": "control/security",
        "spreadsheet_B": "commercial ledger",
        "spreadsheet_C": "operational sheets",
        "invoice_batch_size": settings.invoice_batch_size,
        "primary_gateway": "postgres",
        "sheets_gateway": "google_sheets_api_v4 (sync only)",
    }