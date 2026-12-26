# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/command_handler.py

from __future__ import annotations

from src.whatsapp.command_handler import WhatsAppCommandHandler as ReportCommandHandler
from src.whatsapp.crud import WhatsAppCrud
from src.ui.emojis import LOGOUT_MSG


class CommandHandler:

    def __init__(self, repository, user_service=None, access_manager=None):
        self.handler = ReportCommandHandler(
            repository=repository,
            user_service=user_service,
            access_manager=access_manager,
        )
        self.crud = WhatsAppCrud(
            user_service=user_service,
            access_manager=access_manager,
        )

    def handle(self, command):
        if command is None:
            return self.handler._show_menu()

        try:
            command_name = self.handler._command_name(command)
        except (ValueError, AttributeError):
            return self.handler._show_menu()

        # ============================================================
        # HELP & MENU
        # ============================================================
        if command_name in ["help", "bantuan"]:
            return self.handler._show_help()

        if command_name in ["menu", "crud", "menu crud", "main menu"]:
            return self.handler._show_menu()

        # ============================================================
        # CRUD COMMANDS (1-5 or CREATE/READ/UPDATE/DELETE)
        # ============================================================
        crud_action = WhatsAppCrud.resolve_action(command_name)
        if crud_action in {"CREATE", "READ", "UPDATE", "DELETE"}:
            return self.handler._handle_crud(command)

        # ============================================================
        # LOGOUT - handled by application.py
        # ============================================================
        if command_name == "logout":
            return {
                "status": "LOGOUT",
                "message": LOGOUT_MSG,
            }

        # ============================================================
        # REPORT COMMANDS - forward to main handler
        # ============================================================
        report_commands = [
            "laporan pengiriman",
            "laporan produksi",
            "laporan piutang",
            "list belum pembayaran",
            "invoice jatuh tempo",
        ]

        if command_name in report_commands:
            return self.handler.handle(command)

        # ============================================================
        # UNKNOWN COMMAND
        # ============================================================
        return self.handler._unknown_command()

    # ============================================================
    # DELEGATED METHODS (untuk kompatibilitas)
    # ============================================================

    def check_identity(self, sender: str):
        return self.handler.check_identity(sender)

    def handle_event(self, event):
        return self.handler.handle_event(event)

    def authorize(self, command) -> bool:
        return True

    def _show_menu(self) -> str:
        return self.handler._show_menu()

    def _show_help(self) -> str:
        return self.handler._show_help()

    def _unknown_command(self) -> dict:
        return self.handler._unknown_command()

    def _handle_crud(self, command):
        return self.handler._handle_crud(command)

    @staticmethod
    def _command_name(command) -> str:
        return ReportCommandHandler._command_name(command)


__all__ = ["CommandHandler"]