"""Wizard: Input Penjualan (7 langkah).

Operasi backend: `transaksi.penjualan` via `PenjualanRepository.create`.

"""
from __future__ import annotations

from datetime import datetime

from src.services import query_filter as qf
from src.whatsapp.wizards.base import WizardSpec, register_wizard
from src.ui import ERR, SEPARATOR_LIGHT, format_idr

_PRODUCT_LIST = (
    "Es Kristal Kecil 20Kg",
    "Es Kristal Kecil 10Kg",
    "Es Kristal Tanggung 20Kg",
    "Es Kristal Tanggung 10Kg",
    "Es Serut 20Kg",
)


def _start(handler, sender: str, user_id: str) -> dict:
    handler._authorize(user_id, "penjualan.create")
    handler.context_manager.set(
        sender,
        {
            "action": "input_penjualan",
            "step": 1,
            "data": {},
            "user_id": user_id,
        },
    )
    return {
        "status": "PROMPT",
        "message": (
            "📝 *Input Penjualan - Langkah 1/7*\n"
            "Masukkan *Nama Pelanggan/Agen*.\n"
            "Ketik *batal* untuk membatalkan."
        ),
    }


def _step(handler, sender: str, text: str, context: dict) -> dict:
    step = context.get("step", 1)
    data = context.setdefault("data", {})
    value = str(text or "").strip()
    if not value:
        return {"status": "ERROR", "message": f"{ERR}Input tidak boleh kosong."}

    if step == 1:
        data["agen"] = value
        context["step"] = 2
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": (
                "📝 *Langkah 2/7 - Produk*\n"
                "1. Es Kristal Kecil 20Kg\n"
                "2. Es Kristal Kecil 10Kg\n"
                "3. Es Kristal Tanggung 20Kg\n"
                "4. Es Kristal Tanggung 10Kg\n"
                "5. Es Serut 20Kg\n\n"
                "Ketik nomor 1-5."
            ),
        }

    if step == 2:
        if not value.isdigit() or not (1 <= int(value) <= len(_PRODUCT_LIST)):
            return {"status": "ERROR", "message": f"{ERR}Pilih nomor 1-5."}
        data["product_column"] = _PRODUCT_LIST[int(value) - 1]
        context["step"] = 3
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": "📝 *Langkah 3/7 - Kuantitas (sak/kg)*",
        }

    if step == 3:
        parsed_qty = qf.to_number(value)
        if parsed_qty is None or float(parsed_qty) <= 0:
            return {"status": "ERROR", "message": f"{ERR}Kuantitas harus angka > 0."}
        data["qty"] = float(parsed_qty)
        context["step"] = 4
        handler.context_manager.set(sender, context)
        return {"status": "PROMPT", "message": "📝 *Langkah 4/7 - Harga Satuan (Rp)*"}

    if step == 4:
        parsed_harga = qf.to_number(value)
        if parsed_harga is None or float(parsed_harga) < 0:
            return {"status": "ERROR", "message": f"{ERR}Harga harus angka >= 0."}
        data["harga"] = float(parsed_harga)
        context["step"] = 5
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": "📝 *Langkah 5/7 - Jatuh Tempo (DD/MM/YYYY)*\nKetik '-' jika belum ada.",
        }

    if step == 5:
        data["jatuh_tempo"] = "" if value == "-" else value
        context["step"] = 6
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": "📝 *Langkah 6/7 - Pembayaran Awal (Rp)*\nKetik 0 jika belum bayar.",
        }

    if step == 6:
        parsed_bayar = qf.to_number(value)
        if parsed_bayar is None or float(parsed_bayar) < 0:
            return {"status": "ERROR", "message": f"{ERR}Pembayaran harus angka >= 0."}
        data["pembayaran"] = float(parsed_bayar)
        context["step"] = 7
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": "📝 *Langkah 7/7 - Metode: Ambil atau Kirim?*",
        }

    if step == 7:
        if value.lower() not in {"ambil", "kirim"}:
            return {"status": "ERROR", "message": f"{ERR}Jawab: Ambil atau Kirim."}
        data["ambil_kirim"] = value.capitalize()
        try:
            handler._authorize(
                context.get("user_id") or handler._get_user_id(sender),
                "penjualan.create",
            )
        except PermissionError as exc:
            handler.context_manager.clear(sender)
            return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
        try:
            from src.repositories.penjualan_repository import PenjualanRepository
            repo = PenjualanRepository()
            repo.select_worksheet(data["agen"])
            payload = {
                "tanggal": datetime.now().strftime("%Y-%m-%d"),
                "nama_agen": data["agen"],
                "nama_customer": data["agen"],
                "kristal": data["qty"] if "Kristal" in data["product_column"] else 0,
                "serut": data["qty"] if "Serut" in data["product_column"] else 0,
                "harga": data["harga"],
                "jumlah": data["qty"] * data["harga"],
                "pengiriman": data["ambil_kirim"],
                "catatan": f"JT: {data['jatuh_tempo'] or '-'}",
            }
            repo.create(payload)
            handler.context_manager.clear(sender)
            return {
                "status": "SUCCESS",
                "message": (
                    "✅ *Input Penjualan Tersimpan*\n"
                    f"{SEPARATOR_LIGHT}\n"
                    f"👤 Agen       : {data['agen']}\n"
                    f"📦 Produk     : {data['product_column']}\n"
                    f"⚖️ Qty        : {data['qty']}\n"
                    f"💵 Harga      : {format_idr(data['harga'])}\n"
                    f"💰 Total      : {format_idr(data['qty'] * data['harga'])}\n"
                    f"⏳ JT         : {data['jatuh_tempo'] or '-'}\n"
                    f"💳 Pembayaran : {format_idr(data['pembayaran'])}\n"
                    f"🚚 Metode     : {data['ambil_kirim']}\n"
                    f"{SEPARATOR_LIGHT}"
                ),
            }
        except Exception as exc:
            handler.context_manager.clear(sender)
            return {"status": "ERROR", "message": f"{ERR}Gagal: {exc}"}

    handler.context_manager.clear(sender)
    return {"status": "ERROR", "message": f"{ERR}State input penjualan tidak valid."}


register_wizard(WizardSpec(
    name="input_penjualan",
    total_steps=7,
    start=_start,
    step=_step,
    description="Input penjualan (7 langkah) via PenjualanRepository.",
))