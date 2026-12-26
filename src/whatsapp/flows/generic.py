# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/flows/generic.py
"""Generic CRUD state untuk menu Kelola (update_menu) / Hapus (delete_menu).
"""
from __future__ import annotations

import json
from typing import Any

from src.ui import ERR, SEPARATOR_LIGHT, SESSION_INVALID

_ENTITY_LABELS: dict[str, str] = {
    "production": "Produksi",
    "penjualan": "Penjualan",
    "delivery": "Pengiriman",
    "invoice": "Invoice",
    "reject": "Riject",
    "payment": "Pembayaran",
    "commission": "Komisi",
    "customer": "Customer",
    "product": "Produk",
    "category": "Kategori",
    "unit": "Satuan",
    "role": "Role",
    "permission": "Permission",
    "user_role": "User Role",
    "user_scope": "User Scope",
    "request": "Request",
    "output": "Output",
    "user": "User",
    "cctv": "CCTV",
}


def _parse_json_or_kv(raw: str) -> dict[str, Any]:
    text = str(raw or "").strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data:
            return data
    except (json.JSONDecodeError, ValueError):
        pass
    out: dict[str, Any] = {}
    for pair in text.split(";"):
        if "=" not in pair:
            raise ValueError(
                "Format data tidak valid. Gunakan JSON atau key=value;key=value."
            )
        k, v = pair.split("=", 1)
        k = k.strip()
        if not k:
            raise ValueError("Nama field tidak boleh kosong.")
        out[k] = v.strip()
    if not out:
        raise ValueError("Data tidak boleh kosong.")
    return out


def start_generic_crud_flow(
    handler,
    sender: str,
    user_id: str,
    operation: str,
    entity: str,
) -> dict:
    if not user_id:
        return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
    stage = (
        "generic_create"
        if operation == "CREATE"
        else "generic_read"
        if operation == "READ"
        else "generic_update"
        if operation == "UPDATE"
        else "generic_delete"
    )
    handler.context_manager.set(
        sender,
        {
            "action": stage,
            "user_id": user_id,
            "operation": operation,
            "entity": entity,
        },
    )
    label = _ENTITY_LABELS.get(entity, entity.title())
    if operation == "CREATE":
        return {
            "status": "CRUD_CREATE_DATA",
            "message": (
                f"*✏️ INPUT {label.upper()}*\n"
                f"{SEPARATOR_LIGHT}\n\n"
                f"Masukkan data {label}.\n"
                "📋 Field: field sesuai database\n\n"
                'Format: JSON {"field":"value"}\n'
                f"0 / BACK = Kembali\n"
                f"{SEPARATOR_LIGHT}"
            ),
        }
    if operation == "UPDATE":
        return {
            "status": "CRUD_RECORD_ID",
            "message": (
                f"*🔧 KELOLA {label.upper()}*\n"
                f"{SEPARATOR_LIGHT}\n\n"
                "Masukkan ID data yang akan diubah.\n"
                f"0 / BACK = Kembali\n"
                f"{SEPARATOR_LIGHT}"
            ),
        }
    return {
        "status": "CRUD_RECORD_ID",
        "message": (
            f"*🗑️ HAPUS {label.upper()}*\n"
            f"{SEPARATOR_LIGHT}\n\n"
            "Masukkan ID data yang akan dihapus.\n"
            f"0 / BACK = Kembali\n"
            f"{SEPARATOR_LIGHT}"
        ),
    }


def handle_generic_crud_context(
    handler,
    sender: str,
    raw: str,
    context: dict,
) -> dict:
    if raw.lower() in {"back", "kembali"} or raw == "0":
        handler.context_manager.clear(sender)
        return handler._show_menu()

    op = context["operation"]
    entity = context["entity"]
    user_id = context["user_id"]
    stage = context.get("stage")

    if op == "READ":
        try:
            from src.whatsapp.crud import CrudCommand
            result = handler.crud.execute(
                CrudCommand("READ", entity), user_id=user_id
            )
            handler.context_manager.clear(sender)
            return {
                "status": "SUCCESS",
                "message": (
                    f"✅ READ {entity.upper()} berhasil.\n\n"
                    f"{handler._format_crud_data(result.get('data'))}"
                ),
            }
        except Exception as exc:
            return {"status": "ERROR", "message": f"{ERR}{str(exc)}"}

    if op == "CREATE":
        try:
            data = _parse_json_or_kv(raw)
            from src.whatsapp.crud import CrudCommand
            result = handler.crud.execute(
                CrudCommand("CREATE", entity, data=data), user_id=user_id
            )
            handler.context_manager.clear(sender)
            return {
                "status": "SUCCESS",
                "message": (
                    f"✅ CREATE {entity.upper()} berhasil.\n\n"
                    f"{handler._format_crud_data(result.get('data'))}"
                ),
            }
        except Exception as exc:
            return {"status": "ERROR", "message": f"{ERR}{str(exc)}"}

    if not stage:
        context["stage"] = "record_id"
        context["record_id"] = raw
        handler.context_manager.set(sender, context)
        if op == "UPDATE":
            try:
                headers = handler.crud._service(entity).headers()
                fields = ", ".join(headers)
            except Exception:
                fields = "field sesuai database"
            return {
                "status": "CRUD_UPDATE_DATA",
                "message": (
                    f"Masukkan perubahan untuk ID {raw}.\n"
                    f"📋 Field: {fields}\n\n"
                    'Format JSON: {"field":"value"}\n'
                    "0 / BACK = Kembali"
                ),
            }
        context["stage"] = "delete_confirm"
        handler.context_manager.set(sender, context)
        return {
            "status": "CRUD_DELETE_CONFIRM",
            "message": (
                f"⚠️ Yakin menghapus {entity.upper()} dengan ID {raw}?\n"
                "Balas YA untuk konfirmasi, TIDAK untuk batal."
            ),
        }

    if op == "UPDATE":
        try:
            data = _parse_json_or_kv(raw)
            from src.whatsapp.crud import CrudCommand
            result = handler.crud.execute(
                CrudCommand(
                    "UPDATE",
                    entity,
                    record_id=context["record_id"],
                    data=data,
                ),
                user_id=user_id,
            )
            handler.context_manager.clear(sender)
            return {
                "status": "SUCCESS",
                "message": (
                    f"✅ UPDATE {entity.upper()} berhasil.\n\n"
                    f"{handler._format_crud_data(result.get('data'))}"
                ),
            }
        except Exception as exc:
            return {"status": "ERROR", "message": f"{ERR}{str(exc)}"}

    if context.get("stage") == "delete_confirm":
        if raw.upper() not in {"YA", "TIDAK"}:
            return {
                "status": "CRUD_DELETE_CONFIRM",
                "message": "Balas YA untuk konfirmasi, TIDAK untuk batal.",
            }
        if raw.upper() == "TIDAK":
            handler.context_manager.clear(sender)
            return {
                "status": "CANCELLED",
                "message": (
                    "↩️ Penghapusan dibatalkan.\n\n"
                    + handler._show_menu()["message"]
                ),
            }
        try:
            from src.whatsapp.crud import CrudCommand
            handler.crud.execute(
                CrudCommand(
                    "DELETE",
                    entity,
                    record_id=context["record_id"],
                    confirmed=True,
                ),
                user_id=user_id,
            )
            handler.context_manager.clear(sender)
            return {
                "status": "SUCCESS",
                "message": f"✅ DELETE {entity.upper()} berhasil.",
            }
        except Exception as exc:
            return {"status": "ERROR", "message": f"{ERR}{str(exc)}"}

    return {
        "status": "ERROR",
        "message": f"{ERR}State proses tidak valid. Ketik MENU.",
    }


__all__ = ["start_generic_crud_flow", "handle_generic_crud_context"]