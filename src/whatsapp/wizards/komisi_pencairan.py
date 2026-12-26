"""[REFACTOR-WIZARD-NUMBER] `_to_float` diganti `qf.parse_user_number`.

"""
from __future__ import annotations

from src.services import query_filter as qf
from src.services.komisi_service import CommissionService
from src.whatsapp.wizards.base import WizardSpec, register_wizard
from src.ui import ERR, SEPARATOR_LIGHT, format_idr


def _start(handler, sender: str, user_id: str) -> dict:
    handler._authorize(user_id, "komisi.create")
    handler.context_manager.set(
        sender,
        {
            "action": "pencairan_komisi",
            "step": 1,
            "user_id": user_id,
        },
    )
    return {
        "status": "PROMPT",
        "message": (
            "💰 *PENCAIRAN KOMISI - Langkah 1/2*\n"
            f"{SEPARATOR_LIGHT}\n\n"
            "Masukkan *record_id* komisi "
            "(format: NAMA_SHEET:ROW_NUMBER).\n"
            "Contoh: CITRA:15\n\n"
            "Ketik *batal* untuk membatalkan."
        ),
    }


def _step(handler, sender: str, text: str, context: dict) -> dict:
    step = context.get("step", 1)
    value = str(text or "").strip()
    if not value:
        return {"status": "ERROR", "message": f"{ERR}Input tidak boleh kosong."}

    if step == 1:
        if ":" not in value:
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Format record_id harus "
                    "NAMA_SHEET:ROW_NUMBER (contoh: CITRA:15)."
                ),
            }
        context["record_id"] = value
        context["step"] = 2
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": (
                f"✅ Record: {value}\n\n"
                "📝 *Langkah 2/2 - Jumlah Pencairan (Rp)*"
            ),
        }

    if step == 2:
        parsed_amount = qf.to_number(value)
        if parsed_amount is None or float(parsed_amount) <= 0:
            return {
                "status": "ERROR",
                "message": f"{ERR}Jumlah harus angka > 0.",
            }
        amount = float(parsed_amount)

        try:
            handler._authorize(
                context.get("user_id") or handler._get_user_id(sender),
                "komisi.create",
            )
            result = CommissionService().pay_commission(
                context["record_id"], amount
            )
            handler.context_manager.clear(sender)
            paid_fmt = f"Rp{float(result.get('commission_paid') or 0):,.0f}".replace(",", ".")
            saldo_fmt = f"Rp{float(result.get('commission_balance') or 0):,.0f}".replace(",", ".")
            return {
                "status": "SUCCESS",
                "message": (
                    "✅ *Pencairan Komisi Tersimpan*\n"
                    f"{SEPARATOR_LIGHT}\n"
                    f"📋 Record     : {result.get('record_id', '-')}\n"
                    f"👤 Sub Agen   : {result.get('sub_agent') or '-'}\n"
                    f"💰 Jumlah     : {format_idr(amount)}\n"
                    f"💵 Total Cair : {paid_fmt}\n"
                    f"📊 Sisa Saldo : {saldo_fmt}\n"
                    f"{SEPARATOR_LIGHT}"
                ),
            }
        except Exception as exc:
            handler.context_manager.clear(sender)
            return {
                "status": "ERROR",
                "message": f"{ERR}Pencairan komisi gagal: {exc}",
            }

    handler.context_manager.clear(sender)
    return {
        "status": "ERROR",
        "message": f"{ERR}State pencairan komisi tidak valid.",
    }


register_wizard(WizardSpec(
    name="pencairan_komisi",
    total_steps=2,
    start=_start,
    step=_step,
    description="Pencairan komisi (2 langkah) via CommissionService.",
))