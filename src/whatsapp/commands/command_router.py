# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/commands/command_router.py

from __future__ import annotations

from src.config.constants import SUPPORTED_COMMANDS


class CommandRouter:
    """
    Router command WhatsApp.

    Bertanggung jawab menentukan handler berdasarkan
    command yang sudah dinormalisasi dan divalidasi.

    Router tidak menjalankan business logic.
    """

    def __init__(self, handlers=None):
        self.handlers = dict(handlers or {})

    def register(self, command, handler):
        command = str(command or "").strip().lower()

        if command not in SUPPORTED_COMMANDS:
            raise ValueError(
                f"Command tidak didukung: {command}"
            )

        if not callable(handler):
            raise TypeError(
                "Handler command harus callable."
            )

        self.handlers[command] = handler
        return self

    def resolve(self, command):
        command_name = getattr(command, "command", None)

        if command_name is None:
            raise TypeError(
                "Command harus berupa WhatsAppCommand."
            )

        command_name = (
            str(command_name)
            .strip()
            .lower()
        )

        if command_name not in SUPPORTED_COMMANDS:
            raise ValueError(
                "Command tidak dikenali."
            )

        handler = self.handlers.get(command_name)

        if handler is None:
            raise ValueError(
                f"Handler command belum terdaftar: {command_name}"
            )

        return handler

    def dispatch(self, command):
        handler = self.resolve(command)

        return handler(
            command.parameter,
            command.parameter_type,
        )