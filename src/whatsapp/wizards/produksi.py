"""Wizard: Input Produksi (10 langkah).
Operasi backend: PostgreSQL `operasional.produksi` via `ProductionService`.
Sebelumnya inline di `command_handler._handle_input_produksi`. Dipindah
ke registry agar `_STEP_ACTIONS = all_wizard_names()` tunggal sumber.
"""
from __future__ import annotations

from src.services import query_filter as qf
from src.whatsapp.wizards.base import WizardSpec, register_wizard
from src.ui import ERR, SEPARATOR_LIGHT


def _start(handler, sender: str, user_id: str) -> dict:
    handler._authorize(user_id, "produksi.create")

    crud_cmd = handler.crud.parse("READ product")
    result = handler.crud.execute(crud_cmd, user_id=user_id)
    products = result.get("data", []) if isinstance(result, dict) else []
    active_products = [
        p for p in products
        if str(p.get("status") or "").upper() == "AKTIF"
    ]
    nama_products = sorted({
        p.get("nama_product", "")
        for p in active_products
        if p.get("nama_product")
    })
    if not nama_products:
        return {
            "status": "ERROR",
            "message": f"{ERR}Tidak ada produk aktif. Hubungi admin.",
        }

    handler.context_manager.set(
        sender,
        {
            "action": "input_produksi",
            "step": 1,
            "data": {},
            "user_id": user_id,
            "products": products,
            "nama_products": nama_products,
            "available_products": active_products,
        },
    )
    lines = [
        "📝 *Input Produksi - Langkah 1/10*",
        SEPARATOR_LIGHT,
        "",
        "Pilih *Nama Produk*:",
    ]
    for i, nama in enumerate(nama_products, 1):
        lines.append(f"{i}. {nama}")
    lines.append("")
    lines.append(
        f"Ketik nomor 1-{len(nama_products)} atau *batal* untuk membatalkan."
    )
    return {"status": "PROMPT", "message": "\n".join(lines)}


def _step(handler, sender: str, text: str, context: dict) -> dict:
    step = context.get("step", 1)
    data = context.setdefault("data", {})
    value = str(text or "").strip()
    if not value:
        return {
            "status": "ERROR",
            "message": f"{ERR}Input tidak boleh kosong. Silakan coba lagi.",
        }

    if step == 1:
        names = context.get("nama_products") or []
        if not value.isdigit() or not (1 <= int(value) <= len(names)):
            return {"status": "ERROR", "message": f"{ERR}Pilih nomor 1-{len(names)}."}
        data["nama_product"] = names[int(value) - 1]
        context["step"] = 2
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": (
                f"✅ Produk: {data['nama_product']}\n\n"
                "📝 *Langkah 2/10 - Tipe Produk*\n"
                "Contoh: Kristal Tanggung / Kristal Kecil / Serut"
            ),
        }

    if step == 2:
        data["type_product"] = value
        context["step"] = 3
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": "📝 *Langkah 3/10 - Berat Satuan (kg)*\nContoh: 20",
        }

    if step == 3:
        parsed_berat = qf.to_number(value)
        if parsed_berat is None or float(parsed_berat) <= 0:
            return {"status": "ERROR", "message": f"{ERR}Berat harus angka > 0."}
        data["berat_satuan_kg"] = float(parsed_berat)
        context["step"] = 4
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": "📝 *Langkah 4/10 - Shift*\nPilih: Shift 1 / Shift 2 / Shift 3",
        }

    if step == 4:
        if value.lower() not in {"shift 1", "shift 2", "shift 3", "1", "2", "3"}:
            return {"status": "ERROR", "message": f"{ERR}Shift harus Shift 1/2/3."}
        n = value[-1]
        data["shift"] = f"Shift {n}"
        context["step"] = 5
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": "📝 *Langkah 5/10 - Produksi Mesin 01 (kg)*",
        }

    for idx, field, label in [
        (5, "mesin_01", "Mesin 01"),
        (6, "mesin_02", "Mesin 02"),
        (7, "mesin_03", "Mesin 03"),
        (8, "stock_awal", "Stok Awal"),
        (9, "stock_akhir", "Stok Akhir"),
    ]:
        if step == idx:
            parsed_val = qf.to_number(value)
            if parsed_val is None or float(parsed_val) < 0:
                return {"status": "ERROR", "message": f"{ERR}{label} harus angka >= 0."}
            data[field] = float(parsed_val)
            context["step"] = idx + 1
            handler.context_manager.set(sender, context)
            if idx < 9:
                next_label = {5: "Mesin 02", 6: "Mesin 03", 7: "Stok Awal", 8: "Stok Akhir"}[idx]
                return {
                    "status": "PROMPT",
                    "message": f"📝 *Langkah {idx+1}/10 - {next_label} (kg)*",
                }
            return {
                "status": "PROMPT",
                "message": "📝 *Langkah 10/10 - Catatan (opsional)*\nKetik '-' jika kosong.",
            }

    if step == 10:
        data["catatan"] = "" if value == "-" else value
        total = data["mesin_01"] + data["mesin_02"] + data["mesin_03"]
        handler.context_manager.clear(sender)
        return {
            "status": "SUCCESS",
            "message": (
                "✅ *Input Produksi Diterima*\n"
                f"{SEPARATOR_LIGHT}\n"
                f"📦 Produk   : {data['nama_product']}\n"
                f"🏷️ Tipe      : {data['type_product']}\n"
                f"⚖️ Berat     : {data['berat_satuan_kg']} kg\n"
                f"⏰ Shift     : {data['shift']}\n"
                f"🏭 M1/M2/M3  : {data['mesin_01']}/{data['mesin_02']}/{data['mesin_03']}\n"
                f"📊 Total     : {total} kg\n"
                f"📦 Stok awal : {data['stock_awal']} → akhir {data['stock_akhir']}\n"
                f"📝 Catatan   : {data['catatan'] or '-'}\n"
                f"{SEPARATOR_LIGHT}\n"
                "Data masuk antrian verifikasi supervisor produksi."
            ),
        }

    handler.context_manager.clear(sender)
    return {"status": "ERROR", "message": f"{ERR}State input produksi tidak valid."}


register_wizard(WizardSpec(
    name="input_produksi",
    total_steps=10,
    start=_start,
    step=_step,
    description="Input produksi (10 langkah) via ProductionService/PostgreSQL.",
))