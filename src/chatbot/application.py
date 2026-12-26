# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/application.py

from __future__ import annotations

import logging
from datetime import datetime

logger = logging.getLogger(__name__)

from dataclasses import dataclass
from typing import Any, Optional

from src.auth.authentication import Authentication
from src.auth.session import SessionManager
from src.auth.auth_service import AuthService
from src.auth.access import AccessManager
from src.services.user_service import UserService
from src.chatbot.message_parser import MessageParser
from src.chatbot.intent_router import IntentRouter
from src.chatbot.context_manager import ConversationContextManager
from src.chatbot.crud_menu import CrudMenuHandler
from src.chatbot.crud_service import CrudService
from src.chatbot.memory import MemoryManager
from src.ai.trainer import IntentTrainer
from src.whatsapp.command_handler import WhatsAppCommandHandler
from src.whatsapp.onboarding import OnboardingHandler
from src.whatsapp.formatter import format_whatsapp
from src.ui import ERR, IDENTITY_FAILED, LOGOUT_MSG, SEPARATOR_LIGHT
from src.chatbot.response_builder import ResponseBuilder
from src.core.phone import normalize_whatsapp_phone


@dataclass
class ChatResult:
    response: Any
    text: str
    command: Any


class ChatBotApplication:
    """
    Main application orchestrator for ChatBot-MPA.

    Integrates:
    - Authentication & Session Management
    - Onboarding (login/register)
    - CRUD operations
    - Reporting (with parameter parsing)
    - AI Intent Recognition & Training
    - User Memory (persistent context)
    - Response formatting for WhatsApp
    """

    # Daftar perintah report yang didukung
    REPORT_COMMANDS = [
        "laporan pengiriman",
        "laporan produksi",
        "laporan penjualan",
        "laporan piutang",
        "list belum pembayaran",
        "invoice jatuh tempo",
    ]

    def __init__(
        self,
        repository,
        intent_router=None,
        message_parser=None,
        command_handler=None,
        response_builder=None,
        auth_service=None,
        context_manager=None,
        session_manager=None,
        authentication=None,
        onboarding=None,
        user_service=None,
        access_manager=None,
        crud_service=None,
        crud_menu=None,
        memory_manager=None,
        intent_trainer=None,
        registration_role_id=None,
    ):
        # Core components
        self.parser = message_parser or MessageParser()
        self.context_manager = context_manager or ConversationContextManager()
        self.authentication = authentication or Authentication()
        self.session_manager = session_manager or SessionManager()
        self.auth_service = auth_service or AuthService(
            authentication=self.authentication,
            sessions=self.session_manager
        )
        self.user_service = user_service or UserService()
        self.access_manager = access_manager or AccessManager()
        self.crud_service = crud_service or CrudService(access_manager=self.access_manager)
        self.crud_menu = crud_menu or CrudMenuHandler(self.crud_service)

        # Memory & learning are lazy: startup must not require Google Sheets.
        self._memory_manager = memory_manager
        self._intent_trainer = intent_trainer

        class _NoopTrainer:
            def learn(self, *args, **kwargs): return None
        self._noop_trainer = _NoopTrainer()

        # Onboarding
        self.onboarding = onboarding or OnboardingHandler(
            auth_service=self.auth_service,
            authentication=self.authentication,
            session_manager=self.session_manager,
            user_service=self.user_service,
            registration_role_id=registration_role_id,
        )

        # Router dan handler
        self.router = intent_router or IntentRouter(
            intent_parser=None,
            context_manager=self.context_manager,
            trainer=self.intent_trainer,
        )
        self.handler = command_handler or WhatsAppCommandHandler(
            repository,
            user_service=self.user_service,
            access_manager=self.access_manager,
            session_manager=self.session_manager,
        )
        self.builder = response_builder or ResponseBuilder()

    # ============================================================
    # [FIX-APPLICATION-RECURSION] Sebelumnya:
    #     return self.memory_manager   ← rekursi tak terbatas
    #     return self.intent_trainer   ← rekursi tak terbatas
    # Akibatnya, setiap akses ke property tersebut memicu RecursionError
    # yang ditelan oleh try/except di `_update_memory_and_train` —
    # fitur memory + training selama ini tidak pernah benar-benar
    # dijalankan. Kedua return diperbaiki menjadi atribut internalnya.
    # ============================================================
    @property
    def memory_manager(self):
        if self._memory_manager is None:
            try:
                self._memory_manager = MemoryManager()
            except Exception:
                self._memory_manager = None
        return self._memory_manager

    @property
    def intent_trainer(self):
        if self._intent_trainer is None:
            try:
                self._intent_trainer = IntentTrainer()
            except Exception:
                self._intent_trainer = self._noop_trainer
        return self._intent_trainer

    # ============================================================
    # PUBLIC METHODS
    # ============================================================

    def handle_text(self, text: str, *, sender: str | None = None) -> ChatResult:
        """
        Proses teks dari user yang sudah authenticated (melalui command router).
        """
        command = self.router.route(text, sender=sender)
        data = self.handler.handle(command)

        # Build response
        response = self.builder.build_from_command_result(
            getattr(command, 'command', 'unknown'),
            data
        )
        return ChatResult(
            response=response,
            text=format_whatsapp(response),
            command=command
        )

    def handle_payload(self, payload: dict) -> ChatResult:
        """
        Entry point utama dari webhook WhatsApp.
        Parse payload, cek session, onboarding, atau langsung proses command.
        """
        event = self.parser.parse(payload)
        if event is None:
            return ChatResult({"status": "ignored"}, "", None)

        sender = str(getattr(event, "sender", "") or "").strip()
        text = str(getattr(event, "text", "") or "").strip()

        if not sender:
            raise ValueError("Sender WhatsApp wajib diisi.")
        if not text:
            return ChatResult({"status": "ignored"}, "", None)

        # Rekam user input ke context
        self.context_manager.record_user(sender, text)

        # Cek session aktif
        session = self.session_manager.get_by_sender(sender)
        if session is not None:
            # User sudah login
            self.onboarding.mark_authenticated(sender, session)
            result = self._handle_authenticated_message(sender, text, session)
            # Rekam respons assistant ke context
            self.context_manager.record_assistant(
                sender,
                result.text,
                command=getattr(result.command, "command", None)
            )
            # Update memory & training
            self._update_memory_and_train(sender, text, result)
            return result

        # Tidak ada session -> onboarding
        state = self.onboarding.get_state(sender)
        if state.value != "NEW":
            # Masih dalam proses onboarding
            response = self.onboarding.handle(sender, text)
            if response is not None:
                if response.get("status") == "AUTHENTICATED":
                    session = self.session_manager.get_by_sender(sender)
                    if session is not None:
                        self.onboarding.mark_authenticated(sender, session)

                    # Setelah login, ROLE006 (Ketua/Kepala Produksi)
                    # langsung diarahkan ke langkah pertama Input Produksi.
                    # Hanya login yang membawa flag auto_route; pesan berikutnya
                    # tetap mengikuti routing/context normal.
                    if response.get("auto_route") == "input_produksi":
                        try:
                            # [FIX-INTEGRASI-7] Method lama
                            # `_handle_input_produksi` sudah dihapus dari
                            # `WhatsAppCommandHandler`. Dispatcher wizard
                            # kanonik sekarang adalah
                            # `_dispatch_step_action(sender, action, text)`
                            # yang memakai registry wizard
                            # (`src/whatsapp/wizards/__init__.py`).
                            production_result = self.handler._dispatch_step_action(
                                sender, "input_produksi", None,
                            )
                            production_message = (
                                production_result.get("message", "")
                                if isinstance(production_result, dict)
                                else str(production_result)
                            )
                            display_name = (
                                response.get("nama_lengkap")
                                or response.get("display_name")
                                or response.get("username", "")
                            )
                            login_header = (
                                "✅ *LOGIN BERHASIL*\n"
                                f"{SEPARATOR_LIGHT}\n"
                                "\n"
                                f"👋 Selamat datang, {display_name}!\n"
                                "\n"
                                "➡️ Anda otomatis diarahkan ke *Input Produksi*.\n"
                                "\n"
                                f"{SEPARATOR_LIGHT}"
                            )
                            response["message"] = login_header + "\n\n" + production_message
                            response["status"] = (
                                production_result.get("status", "PROMPT")
                                if isinstance(production_result, dict)
                                else "PROMPT"
                            )
                            response.pop("auto_route", None)
                        except Exception as exc:
                            # Jangan menggagalkan login bila prompt produksi gagal.
                            # User tetap menerima hasil autentikasi normal.
                            response.pop("auto_route", None)
                            logger.exception("Auto-route Input Produksi gagal: %s", exc)
                result = ChatResult(response, response.get("message", ""), None)
                self.context_manager.record_assistant(sender, result.text)
                self._update_memory_and_train(sender, text, result)
                return result

        # Awal onboarding (belum pernah interaksi)
        identity = self.handler.handle_event(event)
        if identity.get("status") == "ONBOARDING":
            prompt = self.onboarding.start(sender)
            result = ChatResult(
                {"status": "ONBOARDING", "sender": sender, "message": prompt},
                prompt,
                None
            )
            self.context_manager.record_assistant(sender, prompt)
            # Init memory when persistence is available; never block onboarding.
            if self.memory_manager is not None:
                self.memory_manager.get_user_memory(sender)
            return result

        # User terdaftar tapi belum login -> AUTO-LOGIN via nomor WhatsApp
        # (nomor adalah identitas terverifikasi, bukan password).
        if identity.get("status") == "AUTHENTICATION_REQUIRED":
            phone = normalize_whatsapp_phone(
                getattr(event, "phone_number", None)
            ) or normalize_whatsapp_phone(sender)
            if phone:
                try:
                    auto_result = self.onboarding.auto_login_registered_user(
                        sender,
                        identity.get("user"),
                        nomor_whatsapp=phone,
                    )
                except RuntimeError as exc:
                    logger.error("Auto-login gagal untuk sender=%s: %s", sender, exc, exc_info=True)
                    message = IDENTITY_FAILED
                    result = ChatResult({"status": "ERROR", "message": message}, message, None)
                    self.context_manager.record_assistant(sender, message)
                    return result

                if auto_result and auto_result.get("status") == "AUTHENTICATED":
                    session = self.session_manager.get_by_sender(sender)
                    if session is not None:
                        self.onboarding.mark_authenticated(sender, session)
                        try:
                            authenticated_result = self._handle_authenticated_message(
                                sender, text, session
                            )
                        except Exception as exc:
                            logger.exception("Proses command auto-login gagal: %s", exc)
                            authenticated_result = None
                        if authenticated_result is not None:
                            auto_result["message"] = (
                                f"{auto_result.get('message', '')}\n\n{authenticated_result.text}"
                            )
                            auto_result["command"] = getattr(
                                authenticated_result.command, "command", None
                            )
                            self.context_manager.record_assistant(
                                sender,
                                auto_result["message"],
                                command=getattr(authenticated_result.command, "command", None),
                            )
                            self._update_memory_and_train(sender, text, authenticated_result)
                            return ChatResult(auto_result, auto_result["message"], authenticated_result.command)
                        # Tidak ada command lanjutan: kirim konfirmasi login saja.
                        result = ChatResult(auto_result, auto_result.get("message", ""), None)
                        self.context_manager.record_assistant(sender, result.text)
                        return result
            # Auto-login tidak tersedia -> proses manual YA/TIDAK
            self.onboarding.start(sender)
            response = self.onboarding.handle(sender, "YA")
            result = ChatResult(response, response.get("message", ""), None)
            self.context_manager.record_assistant(sender, result.text)
            return result

    # ============================================================
    # PRIVATE METHODS
    # ============================================================

    def _handle_authenticated_message(self, sender: str, text: str, session) -> ChatResult:
        """
        Proses pesan dari user yang sudah authenticated.
        """
        user_id = session.user_id
        text_stripped = text.strip()
        lower = text_stripped.lower()
        upper = text_stripped.upper()

        # ------------------------------------------------------------
        # 1. ROUTING LAPORAN (dengan parsing parameter yang benar)
        # ------------------------------------------------------------
        matched_command = None
        parameter = None
        parameter_type = None

        for cmd in self.REPORT_COMMANDS:
            if lower == cmd or (
                lower.startswith(cmd) and lower[len(cmd)].isspace()
            ):
                matched_command = cmd
                rest = text_stripped[len(cmd):].strip()
                if rest:
                    parameter = rest
                    # Tentukan parameter_type
                    if any(term in rest.lower() for term in ("hari ini", "today")):
                        parameter_type = "today"
                    elif rest.lower() in {"kemarin", "kemaren", "yesterday"}:
                        parameter_type = "yesterday"
                    elif rest.lower().startswith("bulan"):
                        parameter_type = "month"
                    elif rest.lower().startswith("tahun"):
                        parameter_type = "year"
                    else:
                        try:
                            datetime.strptime(rest, "%d-%m-%Y")
                            parameter_type = "date"
                        except ValueError:
                            parameter_type = "name"
                else:
                    # Jika command hanya "laporan pengiriman" tanpa parameter, default hari ini
                    if cmd != "laporan piutang":
                        parameter_type = "today"
                break

        if lower.startswith("laporan transaksi"):
            matched_command = "laporan penjualan"
            rest = text_stripped[len("laporan transaksi"):].strip()
            parameter = rest or "hari ini"
            parameter_type = "today" if not rest or rest.lower() in {"hari ini", "today"} else (
                "yesterday" if rest.lower() in {"kemarin", "kemaren", "yesterday"} else "date"
            )

        # Perintah "laporan" saja -> tampilkan menu
        if lower == "laporan":
            matched_command = "laporan"
            parameter = None
            parameter_type = None

        if matched_command:
            return self._handle_report_command(sender, text_stripped, matched_command, parameter, parameter_type, user_id)

        # ------------------------------------------------------------
        # 2. LOGOUT
        # ------------------------------------------------------------
        if upper == "LOGOUT":
            return self._logout_result(sender)

        # ------------------------------------------------------------
        # 3. MENU CRUD
        # ------------------------------------------------------------
        if upper in {"CRUD", "MENU", "MENU CRUD", "0", "BACK"}:
            result = self.crud_menu.handle(sender, text, user_id)
            if result.get("status") == "LOGOUT":
                return self._logout_result(sender)
            return ChatResult(result, result.get("message", ""), None)

        if upper in {"1", "2", "3", "4", "5"}:
            result = self.crud_menu.handle(sender, text, user_id)
            if result.get("status") == "LOGOUT":
                return self._logout_result(sender)
            return ChatResult(result, result.get("message", ""), None)

        # ------------------------------------------------------------
        # 4. PERINTAH LAINNYA (via IntentRouter)
        # ------------------------------------------------------------
        try:
            return self.handle_text(text, sender=sender)
        except ValueError as exc:
            # Intent tidak dikenali -> catat untuk training
            self.intent_trainer.learn(text, "unknown", is_correct=False)
            return ChatResult(
                {"status": "clarification", "sender": sender, "message": str(exc)},
                str(exc),
                None
            )
        except PermissionError as exc:
            return ChatResult(
                {"status": "ACCESS_DENIED", "sender": sender, "message": f"{ERR}{exc}"},
                str(exc),
                None
            )

    def _handle_report_command(self, sender: str, raw_text: str, cmd: str, parameter: Optional[str], parameter_type: Optional[str], user_id: str) -> ChatResult:
        """Handle report command dengan parsing yang benar."""
        class DummyCommand:
            def __init__(self, c, raw, param, ptype, uid):
                self.command = c
                self.raw_text = raw
                self.name = c
                self.parameter = param
                self.parameter_type = ptype
                self.user_id = uid
                self.user = {"user_id": uid}

        dummy = DummyCommand(cmd, raw_text, parameter, parameter_type, user_id)

        # Eksekusi handler
        result = self.handler.handle(dummy)

        # Jika hasil adalah dict yang sudah berisi status dan message, langsung return
        if isinstance(result, dict):
            # Pastikan status untuk menu laporan adalah "MENU"
            if cmd == "laporan" and "MENU LAPORAN" in result.get("message", ""):
                result["status"] = "MENU"
            return ChatResult(result, result.get("message", ""), dummy)

        # Jika hasil berupa string, bungkus sebagai SUCCESS
        if isinstance(result, str):
            return ChatResult(
                {"status": "SUCCESS", "message": result},
                result,
                dummy
            )

        # Fallback
        return ChatResult(
            {"status": "SUCCESS", "message": str(result)},
            str(result),
            dummy
        )

    def _logout_result(self, sender: str) -> ChatResult:
        """Handle logout dan bersihkan memory."""
        ok = self.logout(sender)
        if ok:
            # Hapus memory user saat logout
            if self.memory_manager is not None:
                self.memory_manager.clear_memory(sender)
            text = LOGOUT_MSG
        else:
            text = "Tidak ada session aktif."
        return ChatResult(
            {"status": "LOGOUT", "sender": sender, "message": text},
            text,
            None
        )

    def _update_memory_and_train(self, sender: str, user_input: str, result: ChatResult) -> None:
        """Update memory pengguna dan lakukan training dari interaksi."""
        try:
            # Ambil memory
            memory = self.memory_manager.get_user_memory(sender)
            if not memory:
                return

            # Update jumlah interaksi dan waktu aktif
            memory["total_interactions"] = memory.get("total_interactions", 0) + 1
            memory["last_active"] = __import__('datetime').datetime.now().isoformat()

            # Simpan command terakhir jika ada
            if result.command:
                cmd_name = getattr(result.command, 'command', '')
                if cmd_name:
                    memory["last_command"] = cmd_name
                    # Training: catat pola yang berhasil
                    self.intent_trainer.learn(user_input, cmd_name, is_correct=True)

            # Jika respons adalah clarfication, catat sebagai tidak dikenali
            if isinstance(result.response, dict) and result.response.get("status") == "clarification":
                self.intent_trainer.learn(user_input, "unknown", is_correct=False)

            # Simpan memory
            self.memory_manager.update_memory(sender, memory)

        except Exception:
            # Jangan biarkan error memory/training mengganggu flow utama
            pass

    # ============================================================
    # SESSION MANAGEMENT
    # ============================================================

    def get_session(self, sender: str):
        sender = str(sender or "").strip()
        return self.session_manager.get_by_sender(sender) if sender else None

    def is_authenticated(self, sender: str) -> bool:
        return self.get_session(sender) is not None

    def logout(self, sender: str) -> bool:
        sender = str(sender or "").strip()
        if not sender:
            return False
        session = self.get_session(sender)
        if session is None:
            return False
        revoked = self.session_manager.revoke(session.session_id)
        if revoked:
            self.onboarding.reset(sender)
            self.crud_menu.reset(sender)
        return revoked