# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/wizards/invoice_gate.py
"""Wizard: Pembuatan Invoice virtual batching (3 langkah).

[INVOICE-VIRTUAL-BATCHING] Alur & permission di Update :

    Step 1 : user input Nama Agen (divalidasi terhadap ledger B via
             InvoiceService.list_sheets()).
    Step 2 : sistem menampilkan daftar customer dari agen tersebut
             (informasi — supaya user tahu cakupan yang akan dirender).
             User langsung input Tanggal Mulai.
    Step 3 : user input Tanggal Selesai.
             Output → didelegasikan ke InvoiceReport._render_custom_range()
             sehingga format IDENTIK dengan command:
                 "buatkan invoice agen <X> <start> sampai <end>".

[CONSTRAINT] Dalam wizard, mengunakan fungsi :
    - InvoiceService.list_sheets()
    - InvoiceReport._render_custom_range()
    - query_filter.parse_date()
    - staging_master (nama_agen, nama_customer) — kolom existing.
"""
from __future__ import annotations

from sqlalchemy import text

from src.reports.invoice_report import InvoiceReport
from src.services import query_filter as qf
from src.services.invoice_service import InvoiceService
from src.ui import ERR, SEPARATOR_LIGHT
from src.whatsapp.wizards.base import WizardSpec, register_wizard

def _get_customers_from_agen(sheet_name: str) -> list[str]:
    sheet = str(sheet_name or "").strip()
    if not sheet:
        return []
    try:
        engine = InvoiceService._pg_engine()
        with engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT DISTINCT BTRIM(nama_customer) AS nama_customer "
                "  FROM transaksi.staging_master "
                " WHERE LOWER(BTRIM(nama_agen)) = LOWER(BTRIM(:sheet)) "
                "   AND nama_customer IS NOT NULL "
                "   AND BTRIM(nama_customer) <> '' "
                " ORDER BY nama_customer"
            ), {"sheet": sheet}).fetchall()
        return [str(r[0]) for r in rows]
    except Exception:
        return []

def _start(handler, sender: str, user_id: str) -> dict:
    handler._authorize(user_id, "invoice.read")
    handler.context_manager.set(
        sender,
        {
            "action": "pembuatan_invoice",
            "step": 1,
            "user_id": user_id,
            "data": {},
        },
    )
    return {
        "status": "PROMPT",
        "message": (
            "🧾 *PEMBUATAN INVOICE — Langkah 1/3*\n"
            f"{SEPARATOR_LIGHT}\n\n"
            "Masukkan *Nama Agen*.\n"
            "Contoh: ACONG GROUP\n\n"
            "Ketik *batal* untuk membatalkan."
        ),
    }


def _step(handler, sender: str, text: str, context: dict) -> dict:
    step = context.get("step", 1)
    data = context.setdefault("data", {})
    value = str(text or "").strip()

    if not value:
        return {
            "status": "ERROR",
            "message": f"{ERR}Input tidak boleh kosong.",
        }

    if step == 1:
        service = InvoiceService()
        try:
            all_sheets = service.list_sheets()
        except Exception as exc:
            handler.context_manager.clear(sender)
            return {
                "status": "ERROR",
                "message": f"{ERR}Database tidak dapat diakses: {exc}",
            }

        target = value.lower()
        matched = [s for s in all_sheets if s.lower() == target]
        if not matched:
            matched = [s for s in all_sheets if target in s.lower()]

        if not matched:
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Agen '{value}' tidak ditemukan di Database "
                    "Coba lagi atau ketik *batal*."
                ),
            }
        if len(matched) > 1:
            options = "\n".join(f"- {s}" for s in matched)
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Beberapa agen cocok:\n{options}\n\n"
                    "Tuliskan Nama Agen lebih spesifik."
                ),
            }

        sheet = matched[0]
        customers = _get_customers_from_agen(sheet)
        if not customers:
            handler.context_manager.clear(sender)
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Agen '{sheet}' tidak memiliki transaksi di "
                    "Database."
                ),
            }

        data["sheet"] = sheet
        data["customers"] = customers
        context["step"] = 2
        handler.context_manager.set(sender, context)

        customer_list = "\n".join(f"• {c}" for c in customers)
        return {
            "status": "PROMPT",
            "message": (
                f"✅ Agen: *{sheet}*\n\n"
                f"👥 *Customer tersedia:*\n{customer_list}\n\n"
                "📝 *Langkah 2/3 — Tanggal Mulai*\n"
                "Masukkan tanggal mulai (DD-MM-YYYY).\n"
                "Contoh: 21-10-2026"
            ),
        }

# STEP 2: Tanggal Mulai.
    if step == 2:
        start_d = qf.parse_date(value)
        if start_d is None:
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Format tanggal tidak valid. "
                    "Gunakan DD-MM-YYYY."
                ),
            }
        data["start_date"] = start_d.strftime("%d-%m-%Y")
        context["step"] = 3
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": (
                f"✅ Tanggal Mulai: *{data['start_date']}*\n\n"
                "📝 *Langkah 3/3 — Tanggal Selesai*\n"
                "Masukkan tanggal selesai (DD-MM-YYYY).\n"
                "Contoh: 28-10-2026"
            ),
        }

    # ============================================================
    # Step 3: Tanggal Selesai → delegasi ke _render_custom_range.
    # ============================================================
    if step == 3:
        end_d = qf.parse_date(value)
        if end_d is None:
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Format tanggal tidak valid. "
                    "Gunakan DD-MM-YYYY."
                ),
            }
        start_d = qf.parse_date(data["start_date"])
        if start_d is not None and end_d < start_d:
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Tanggal selesai harus ≥ tanggal mulai."
                ),
            }
        data["end_date"] = end_d.strftime("%d-%m-%Y")

        try:
            handler._authorize(
                context.get("user_id") or handler._get_user_id(sender),
                "invoice.read",
            )
        except PermissionError as exc:
            handler.context_manager.clear(sender)
            return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}

        try:
            report = InvoiceReport()
            result = report._render_custom_range(
                data["sheet"],
                {
                    "start_date": data["start_date"],
                    "end_date": data["end_date"],
                },
            )
        except Exception as exc:
            handler.context_manager.clear(sender)
            return {
                "status": "ERROR",
                "message": f"{ERR}Gagal membuat invoice: {exc}",
            }

        handler.context_manager.clear(sender)
        return result

    handler.context_manager.clear(sender)
    return {
        "status": "ERROR",
        "message": f"{ERR}State pembuatan invoice tidak valid.",
    }


register_wizard(WizardSpec(
    name="pembuatan_invoice",
    total_steps=3,
    start=_start,
    step=_step,
    description=(
        "Pembuatan invoice virtual batching (3 langkah): "
        "Agen → Tanggal Mulai → Tanggal Selesai; output setara "
        "command 'buatkan invoice agen <X> <start> sampai <end>'."
    ),
))