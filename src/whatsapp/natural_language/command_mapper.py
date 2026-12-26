# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/natural_language/command_mapper.py
"""Map neutral intents to commands already supported by the active handler."""
from __future__ import annotations

from dataclasses import dataclass
from .intent_parser import IntentParser, ParsedIntent


@dataclass(frozen=True)
class MappedCommand:
    command: str
    parameter: str | None = None
    parameter_type: str | None = None


class CommandMapper:
    _REPORTS = {
        "produksi": "laporan produksi",
        "penjualan": "laporan penjualan",
        "pengiriman": "laporan pengiriman",
        "piutang": "laporan piutang",
        "invoice": "invoice report",
        "product": "daftar produk",
        "customer": "daftar customer",
    }
    _INPUTS = {
        "produksi": "input produksi",
        "penjualan": "input penjualan",
        "pengiriman": "input pengiriman",
    }

    def map(self, intent: ParsedIntent | None) -> MappedCommand | None:
        if intent is None:
            return None

        if intent.action == "LOGOUT":
            return MappedCommand("logout")
        if intent.action == "HELP":
            return MappedCommand("help")
        if intent.action == "MENU":
            return MappedCommand("menu")
        if intent.action == "REPORT_MENU":
            return MappedCommand("laporan")
        if intent.action == "UNPAID_LIST":
            return MappedCommand("list belum pembayaran")
        if intent.action == "INVOICE_DUE":
            return MappedCommand("invoice jatuh tempo")

        if intent.action == "INPUT":
            command = self._INPUTS.get(intent.entity or "")
            return MappedCommand(command) if command else None

        if intent.action == "REPORT":
            command = self._REPORTS.get(intent.entity or "")
            return (
                MappedCommand(command, intent.parameter, intent.parameter_type)
                if command else None
            )

        if intent.action == "UPDATE":
            return MappedCommand("kelola data")
        if intent.action == "DELETE":
            return MappedCommand("hapus data")

        # DAILY_REPORT intentionally remains unmapped because the current
        # handler has no confirmed generic daily-report executor.
        return None


class NaturalLanguageResolver:
    """Single facade used by command_handler."""

    def __init__(self):
        self.intent_parser = IntentParser()
        self.command_mapper = CommandMapper()

    def resolve(self, text: str):
        intent = self.intent_parser.parse(text)
        mapped = self.command_mapper.map(intent)
        if mapped is None:
            return None
        return mapped.command, mapped.parameter, mapped.parameter_type
