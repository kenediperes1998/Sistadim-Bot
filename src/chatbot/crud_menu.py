# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/crud_menu.py

from __future__ import annotations

import json
from typing import Any

from src.chatbot.conversation_state import ConversationState
from src.chatbot.crud_service import CrudService
from src.ui import ERR, LOGOUT_MSG, SEPARATOR_LIGHT, detail_renderer, empty_state, generic_list_renderer
from src.whatsapp.ui import WhatsAppUI


class CrudMenuHandler:
    """Interactive CRUD menu with BACK/0 at every stage and DELETE confirmation."""

    def __init__(self, crud_service: CrudService | None = None):
        self.crud = crud_service or CrudService()
        self._state: dict[str, dict[str, Any]] = {}

    def _ctx(self, sender: str) -> dict[str, Any]:
        return self._state.setdefault(sender, {"stage": "menu"})

    def reset(self, sender: str) -> None:
        self._state.pop(sender, None)

    @staticmethod
    def _back(text: str) -> bool:
        return text.strip().upper() in {"0", "BACK", "KEMBALI"}

    def menu(self, sender: str) -> str:
        ctx = self._ctx(sender)
        ctx.clear()
        ctx.update(stage="menu")
        return WhatsAppUI.crud_menu()

    def _entities(self) -> str:
        lines = [
            "*📊 PILIH JENIS DATA*",
            f"{SEPARATOR_LIGHT}",
            ""
        ]
        entities = self.crud.entities()
        for i, name in enumerate(entities, 1):
            lines.append(f"{i}. {name.upper()}")
        lines.append("")
        lines.append("💡 Kirim nomor atau 0 / BACK")
        lines.append(f"{SEPARATOR_LIGHT}")
        return "\n".join(lines)

    def _entity_from_input(self, text: str) -> str | None:
        value = text.strip()
        if not value.isdigit():
            return None
        index = int(value)
        names = self.crud.entities()
        return names[index - 1] if 1 <= index <= len(names) else None

    # ------------------------------------------------------------------
    # [FIX-AUDIT-22] Helper internal untuk resolusi nama entity.
    #
    # `CrudService.entities()` mengembalikan kunci ENTITY_SPECS dalam
    # bentuk UPPERCASE (mis. "USERS"), sedangkan `WhatsAppCrud._service()`
    # mengharapkan nama canonical lowercase (mis. "user") — sesuai
    # pemetaan `ENTITY_SPECS[<UPPER>][0]`.
    #
    # Sebelum perbaikan, `CrudMenuHandler` memanggil
    # `self.crud._repo(entity)` (method yang tidak pernah ada di
    # `CrudService`) sehingga menu CREATE/UPDATE selalu melempar
    # `AttributeError`. Setelah itu, pemanggilan `_service(entity)`
    # langsung dengan string UPPERCASE melempar `ValueError`.
    # Helper ini memusatkan resolusi pada satu tempat agar tidak
    # terulang di dua lokasi (CREATE dan UPDATE).
    # ------------------------------------------------------------------
    def _headers_for(self, entity_upper: str) -> list[str]:
        key = str(entity_upper or "").strip().upper()
        spec = self.crud.ENTITY_SPECS.get(key)
        if spec is None:
            raise ValueError(f"Jenis data CRUD tidak dikenali: {entity_upper}")
        canonical = spec[0]
        return self.crud.crud._service(canonical).headers()

    def handle(self, sender: str, text: str, user_id: str) -> dict[str, Any]:
        sender = str(sender).strip()
        text = str(text or "").strip()
        ctx = self._ctx(sender)
        stage = ctx.get("stage", "menu")

        # Handle BACK
        if self._back(text):
            if stage == "menu":
                return {"status": "MENU", "message": self.menu(sender)}
            ctx.clear()
            ctx.update(stage="menu")
            return {
                "status": "MENU",
                "message": "↩️ Kembali ke menu utama.\n\n" + self.menu(sender)
            }

        if text.upper() in {"CRUD", "MENU CRUD", "MENU"} and stage == "menu":
            return {"status": "MENU", "message": self.menu(sender)}

        # Stage: MENU
        if stage == "menu":
            options = {
                "1": "CREATE",
                "2": "READ",
                "3": "UPDATE",
                "4": "DELETE",
                "5": "LOGOUT"
            }
            op = options.get(text)
            if not op:
                return {
                    "status": "MENU",
                    "message": f"{ERR}Pilihan tidak valid.\n\n" + self.menu(sender)
                }
            if op == "LOGOUT":
                return {
                    "status": "LOGOUT",
                    "message": LOGOUT_MSG,
                }
            ctx.clear()
            ctx.update(stage="entity", operation=op)
            return {"status": "CRUD_ENTITY", "message": self._entities()}

        # Stage: ENTITY
        if stage == "entity":
            entity = self._entity_from_input(text)
            if not entity:
                return {
                    "status": "CRUD_ENTITY",
                    "message": f"{ERR}Entity tidak valid.\n\n" + self._entities()
                }
            ctx["entity"] = entity
            op = ctx["operation"]

            if op == "READ":
                ctx["stage"] = "read_id"
                return {
                    "status": "CRUD_READ_ID",
                    "message": (
                        f"*🔍 READ {entity.upper()}*\n"
                        f"{SEPARATOR_LIGHT}\n"
                        "\n"
                        "Masukkan ID data, atau ketik ALL untuk semua.\n"
                        "0 / BACK = Kembali\n"
                        f"{SEPARATOR_LIGHT}"
                    )
                }
            if op == "CREATE":
                ctx["stage"] = "create_data"
                # [FIX-AUDIT-22] resolusi entity UPPERCASE → canonical
                # lowercase via _headers_for() (lihat helper di atas).
                headers = self._headers_for(entity)
                return {
                    "status": "CRUD_CREATE_DATA",
                    "message": (
                        f"*✏️ CREATE {entity.upper()}*\n"
                        f"{SEPARATOR_LIGHT}\n"
                        f"\n📋 Field: {', '.join(headers)}\n\n"
                        "Kirim data dalam format:\n"
                        "• JSON: {\"field\":\"value\"}\n"
                        "• key=value;key=value\n\n"
                        "0 / BACK = Kembali\n"
                        f"{SEPARATOR_LIGHT}"
                    )
                }
            # UPDATE atau DELETE
            ctx["stage"] = "record_id"
            return {
                "status": "CRUD_RECORD_ID",
                "message": (
                    f"*🔧 {op} {entity.upper()}*\n"
                    f"{SEPARATOR_LIGHT}\n"
                    "\n"
                    "Masukkan ID data yang akan diproses.\n"
                    "0 / BACK = Kembali\n"
                    f"{SEPARATOR_LIGHT}"
                )
            }

        entity = ctx["entity"]
        op = ctx["operation"]

        # Stage: READ ID
        if stage == "read_id":
            try:
                result = self.crud.read(user_id, entity, text)
            except Exception as exc:
                return {
                    "status": "ACCESS_DENIED" if isinstance(exc, PermissionError) else "ERROR",
                    "message": f"{ERR}{str(exc)}"
                }
            ctx.clear()
            ctx.update(stage="menu")
            return {
                "status": "CRUD_RESULT",
                "message": (
                    f"*✅ READ {entity.upper()} BERHASIL*\n"
                    f"{SEPARATOR_LIGHT}\n\n"
                    f"{self._format_result(result)}\n\n"
                    f"{SEPARATOR_LIGHT}\n"
                    "Ketik MENU untuk kembali"
                )
            }

        # Stage: CREATE DATA
        if stage == "create_data":
            try:
                data = self._parse_data(text)
            except ValueError as exc:
                return {
                    "status": "CRUD_CREATE_DATA",
                    "message": f"{ERR}{str(exc)}\n\nSilakan kirim ulang data."
                }
            try:
                result = self.crud.create(user_id, entity, data)
            except Exception as exc:
                return {
                    "status": "ACCESS_DENIED" if isinstance(exc, PermissionError) else "ERROR",
                    "message": f"{ERR}{str(exc)}"
                }
            ctx.clear()
            ctx.update(stage="menu")
            return {
                "status": "CRUD_RESULT",
                "message": (
                    f"*✅ CREATE {entity.upper()} BERHASIL*\n"
                    f"{SEPARATOR_LIGHT}\n\n"
                    f"{self._format_result(result)}\n\n"
                    f"{SEPARATOR_LIGHT}\n"
                    "Ketik MENU untuk kembali"
                )
            }

        # Stage: RECORD ID (untuk UPDATE atau DELETE)
        if stage == "record_id":
            ctx["record_id"] = text
            if op == "UPDATE":
                ctx["stage"] = "update_data"
                # [FIX-AUDIT-22] resolusi entity UPPERCASE → canonical
                # lowercase via _headers_for() (lihat helper di atas).
                headers = self._headers_for(entity)
                return {
                    "status": "CRUD_UPDATE_DATA",
                    "message": (
                        f"*🔧 UPDATE {entity.upper()}*\n"
                        f"ID: {text}\n"
                        f"{SEPARATOR_LIGHT}\n"
                        f"\n📋 Field: {', '.join(headers)}\n\n"
                        "Kirim perubahan dalam format:\n"
                        "• JSON: {\"field\":\"value\"}\n"
                        "• key=value;key=value\n\n"
                        "0 / BACK = Kembali\n"
                        f"{SEPARATOR_LIGHT}"
                    )
                }
            else:  # DELETE
                ctx["stage"] = "delete_confirm"
                return {
                    "status": "CRUD_DELETE_CONFIRM",
                    "message": (
                        f"*🗑️ DELETE {entity.upper()}*\n"
                        f"ID: {text}\n"
                        f"{SEPARATOR_LIGHT}\n"
                        "\n⚠️  Yakin ingin menghapus data ini?\n"
                        "Balas YA untuk konfirmasi, TIDAK untuk batal.\n"
                        "0 / BACK = Kembali\n"
                        f"{SEPARATOR_LIGHT}"
                    )
                }

        # Stage: UPDATE DATA
        if stage == "update_data":
            try:
                data = self._parse_data(text)
            except ValueError as exc:
                return {
                    "status": "CRUD_UPDATE_DATA",
                    "message": f"{ERR}{str(exc)}\n\nSilakan kirim ulang data."
                }
            try:
                result = self.crud.update(user_id, entity, ctx["record_id"], data)
            except Exception as exc:
                return {
                    "status": "ACCESS_DENIED" if isinstance(exc, PermissionError) else "ERROR",
                    "message": f"{ERR}{str(exc)}"
                }
            ctx.clear()
            ctx.update(stage="menu")
            return {
                "status": "CRUD_RESULT",
                "message": (
                    f"*✅ UPDATE {entity.upper()} BERHASIL*\n"
                    f"{SEPARATOR_LIGHT}\n\n"
                    f"{self._format_result(result)}\n\n"
                    f"{SEPARATOR_LIGHT}\n"
                    "Ketik MENU untuk kembali"
                )
            }

        # Stage: DELETE CONFIRM
        if stage == "delete_confirm":
            upper = text.upper()
            if upper not in {"YA", "TIDAK"}:
                return {
                    "status": "CRUD_DELETE_CONFIRM",
                    "message": f"{ERR}Konfirmasi harus YA atau TIDAK. 0 / BACK = Kembali"
                }
            if upper == "TIDAK":
                ctx.clear()
                ctx.update(stage="menu")
                return {
                    "status": "MENU",
                    "message": "↩️ DELETE dibatalkan.\n\n" + self.menu(sender)
                }
            # YA
            record_id = ctx["record_id"]
            try:
                self.crud.delete(user_id, entity, record_id)
            except Exception as exc:
                return {
                    "status": "ACCESS_DENIED" if isinstance(exc, PermissionError) else "ERROR",
                    "message": f"{ERR}{str(exc)}"
                }
            ctx.clear()
            ctx.update(stage="menu")
            return {
                "status": "CRUD_RESULT",
                "message": (
                    f"*✅ DELETE {entity.upper()} BERHASIL*\n"
                    f"{SEPARATOR_LIGHT}\n\n"
                    f"Data dengan ID {record_id} telah dinonaktifkan.\n\n"
                    f"{SEPARATOR_LIGHT}\n"
                    "Ketik MENU untuk kembali"
                )
            }

        return {"status": "MENU", "message": self.menu(sender)}

    @staticmethod
    def _parse_data(text: str) -> dict[str, Any]:
        raw = text.strip()
        try:
            value = json.loads(raw)
            if not isinstance(value, dict) or not value:
                raise ValueError
            return value
        except Exception:
            data: dict[str, Any] = {}
            for pair in raw.split(";"):
                if "=" not in pair:
                    raise ValueError(
                        "Format data tidak valid. Gunakan key=value;key=value atau JSON."
                    )
                key, value = pair.split("=", 1)
                key = key.strip()
                if not key:
                    raise ValueError("Nama field tidak boleh kosong.")
                data[key] = value.strip()
            if not data:
                raise ValueError("Data tidak boleh kosong.")
            return data

    @staticmethod
    def _format_result(result: Any) -> str:
        if result is None:
            return "Tidak ada data tambahan."
        if isinstance(result, list):
            if not result:
                return empty_state("Tidak ada data ditemukan.")
            return generic_list_renderer(result)
        rendered = detail_renderer(result)
        return rendered if rendered is not None else str(result)