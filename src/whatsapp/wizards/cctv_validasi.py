"""[REFACTOR-WIZARD-NUMBER] `_to_float` diganti `qf.parse_user_number`.

"""
from __future__ import annotations

from typing import Any

from src.services import query_filter as qf
from src.services.pengiriman_service import DeliveryService
from src.whatsapp.wizards.base import WizardSpec, register_wizard
from src.ui import ERR, SEPARATOR_LIGHT


def _start(handler, sender: str, user_id: str) -> dict:
    handler._authorize(user_id, "pengiriman.verify")
    try:
        from src.adapters.spreadsheet_c.operasional import CDeliveryAdapter
        adapter = CDeliveryAdapter()
        sheets = adapter.sheets()
        pending: list[dict[str, Any]] = []
        for sheet in sheets:
            if " " not in str(sheet):
                continue
            try:
                data = adapter.get_delivery_for_sheet(sheet)
            except Exception:
                continue
            for row in data.get("rows", []) or []:
                mobil = str(row.get("mobil") or "").strip()
                if not mobil:
                    continue
                quantities = row.get("quantities") or {}
                qty_total = sum(float(v or 0) for v in quantities.values())
                if qty_total <= 0:
                    continue
                pending.append({
                    "delivery_id": f"{sheet}:{mobil}",
                    "sheet": sheet,
                    "mobil": mobil,
                    "nama_product": ", ".join(str(k) for k in quantities.keys()),
                    "qty_pengiriman": qty_total,
                })
        if not pending:
            return {
                "status": "INFO",
                "message": "📋 Tidak ada pengiriman untuk divalidasi CCTV.",
            }
        handler.context_manager.set(
            sender,
            {
                "action": "validasi_cctv",
                "step": 1,
                "pending_list": pending,
                "selected_index": None,
                "user_id": user_id,
            },
        )
        lines = [
            "📋 *VALIDASI ADMIN CCTV*",
            SEPARATOR_LIGHT,
            "",
            "Pilih pengiriman:",
        ]
        shown = pending[:20]
        for i, item in enumerate(shown, 1):
            lines.append(
                f"{i}. {item['delivery_id']} | Qty: {item['qty_pengiriman']:.2f}"
            )
        lines.append(f"\nKetik nomor 1-{len(shown)} atau *batal*.")
        return {"status": "PROMPT", "message": "\n".join(lines)}
    except Exception as exc:
        return {"status": "ERROR", "message": f"{ERR}{exc}"}


def _step(handler, sender: str, text: str, context: dict) -> dict:
    step = context.get("step", 1)
    pending = context.get("pending_list", [])
    value = str(text or "").strip()

    if step == 1:
        if not value.isdigit() or not (1 <= int(value) <= len(pending)):
            return {
                "status": "ERROR",
                "message": f"{ERR}Pilih nomor 1-{len(pending)}.",
            }
        idx = int(value) - 1
        context["selected_index"] = idx
        context["step"] = 2
        handler.context_manager.set(sender, context)
        item = pending[idx]
        return {
            "status": "PROMPT",
            "message": (
                f"📋 Delivery: {item.get('delivery_id','')}\n"
                f"Qty pengiriman sistem: {item.get('qty_pengiriman','')}\n\n"
                "📝 Masukkan *Qty CCTV* hasil verifikasi:"
            ),
        }

    if step == 2:
        parsed_qty = qf.to_number(value)
        if parsed_qty is None or float(parsed_qty) < 0:
            return {
                "status": "ERROR",
                "message": f"{ERR}Qty CCTV harus angka >= 0.",
            }
        qty_cctv = float(parsed_qty)

        idx = context.get("selected_index", 0)
        item = pending[idx] if 0 <= idx < len(pending) else {}
        delivery_id = str(item.get("delivery_id", ""))
        qty_pengiriman = qf.parse_user_number(item.get("qty_pengiriman", 0))
        try:
            result = DeliveryService().validate_cctv(
                delivery_id,
                {
                    "jumlah_cctv": qty_cctv,
                    "jumlah_pengiriman": qty_pengiriman,
                    "product": item.get("nama_product", ""),
                    "qty": qty_cctv,
                },
            )
        except Exception as exc:
            handler.context_manager.clear(sender)
            return {"status": "ERROR", "message": f"{ERR}Gagal validasi: {exc}"}
        handler.context_manager.clear(sender)
        status = str(result.get("status") or "-")
        emoji = "✅" if status == "MATCH" else "⚠️"
        return {
            "status": "SUCCESS",
            "message": (
                f"{emoji} *Validasi CCTV Tersimpan*\n"
                f"{SEPARATOR_LIGHT}\n"
                f"📋 Delivery : {delivery_id}\n"
                f"📹 Qty CCTV : {qty_cctv}\n"
                f"🚚 Qty Sistem: {qty_pengiriman}\n"
                f"📊 Selisih  : {result.get('selisih', 0)}\n"
                f"📌 Status   : {status}\n"
                f"{SEPARATOR_LIGHT}"
            ),
        }

    handler.context_manager.clear(sender)
    return {
        "status": "ERROR",
        "message": f"{ERR}State validasi CCTV tidak valid.",
    }


register_wizard(WizardSpec(
    name="validasi_cctv",
    total_steps=2,
    start=_start,
    step=_step,
    description="Validasi Admin CCTV (2 langkah) via DeliveryService.validate_cctv.",
))