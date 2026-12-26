"""Wizard: Input Pengiriman (6 langkah).

Operasi backend: validasi via `DeliveryService.validate_create`.

"""
from __future__ import annotations

from datetime import datetime

from src.services import query_filter as qf
from src.whatsapp.wizards.base import WizardSpec, register_wizard
from src.ui import ERR, SEPARATOR_LIGHT


def _start(handler, sender: str, user_id: str) -> dict:
    handler._authorize(user_id, "pengiriman.create")
    handler.context_manager.set(
        sender,
        {
            "action": "input_pengiriman",
            "step": 1,
            "data": {},
            "user_id": user_id,
        },
    )
    return {
        "status": "PROMPT",
        "message": (
            "📝 *Input Pengiriman - Langkah 1/6*\n"
            "Masukkan *Nama Produk*.\n"
            "Ketik *batal* untuk membatalkan."
        ),
    }


def _step(handler, sender: str, text: str, context: dict) -> dict:
    step = context.get("step", 1)
    data = context.setdefault("data", {})
    value = str(text or "").strip()
    if not value:
        return {"status": "ERROR", "message": f"{ERR}Input tidak boleh kosong."}

    prompts = {
        1: ("nama_product", "📝 *Langkah 2/6 - Qty Pengiriman*"),
        2: ("qty", "📝 *Langkah 3/6 - Nama Customer*"),
        3: ("nama_customer", "📝 *Langkah 4/6 - Alamat Pengiriman* (ketik '-' bila kosong)"),
        4: ("alamat_pengiriman", "📝 *Langkah 5/6 - Nomor Mobil*"),
        5: ("nomor_mobil", "📝 *Langkah 6/6 - Keterangan* (ketik '-' bila kosong)"),
    }
    if step in prompts:
        field, next_prompt = prompts[step]
        if field == "qty":
            parsed_qty = qf.to_number(value)
            if parsed_qty is None or float(parsed_qty) <= 0:
                return {"status": "ERROR", "message": f"{ERR}Qty harus angka > 0."}
            data[field] = float(parsed_qty)
        else:
            data[field] = "" if value == "-" else value
        context["step"] = step + 1
        handler.context_manager.set(sender, context)
        return {"status": "PROMPT", "message": next_prompt}

    if step == 6:
        data["keterangan"] = "" if value == "-" else value
        try:
            handler._authorize(
                context.get("user_id") or handler._get_user_id(sender),
                "pengiriman.create",
            )
        except PermissionError as exc:
            handler.context_manager.clear(sender)
            return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
        try:
            from src.services.pengiriman_service import DeliveryService
            DeliveryService.validate_create({
                "tanggal": datetime.now().strftime("%Y-%m-%d"),
                "shift": "S1",
                "kendaraan": data.get("nomor_mobil", "-"),
                "driver": "-",
                "rit": 1,
                "customer": data.get("nama_customer", "-"),
                "produk": data.get("nama_product", "-"),
                "jumlah": data.get("qty", 0),
            })
            handler.context_manager.clear(sender)
            return {
                "status": "SUCCESS",
                "message": (
                    "✅ *Input Pengiriman Diterima*\n"
                    f"{SEPARATOR_LIGHT}\n"
                    f"📦 Produk   : {data['nama_product']}\n"
                    f"⚖️ Qty      : {data['qty']}\n"
                    f"👤 Customer : {data['nama_customer']}\n"
                    f"📍 Alamat   : {data['alamat_pengiriman'] or '-'}\n"
                    f"🚚 Mobil    : {data['nomor_mobil']}\n"
                    f"📝 Ket      : {data['keterangan'] or '-'}\n"
                    f"{SEPARATOR_LIGHT}\n"
                    "Menunggu verifikasi CCTV."
                ),
            }
        except Exception as exc:
            handler.context_manager.clear(sender)
            return {"status": "ERROR", "message": f"{ERR}Gagal: {exc}"}

    handler.context_manager.clear(sender)
    return {"status": "ERROR", "message": f"{ERR}State input pengiriman tidak valid."}


register_wizard(WizardSpec(
    name="input_pengiriman",
    total_steps=6,
    start=_start,
    step=_step,
    description="Input pengiriman (6 langkah) via DeliveryService.validate_create.",
))