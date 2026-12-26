# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/intent_router.py
from __future__ import annotations
from typing import Optional
from src.config.constants import SUPPORTED_COMMANDS
from src.whatsapp.command_parser import parse_command
from src.ai.intent_pattern_resolver import IntentPatternResolver


class IntentRouter:
    """Strict deterministic intent router. Tidak menggunakan LLM atau learned classifier."""
    def __init__(self, intent_parser=None, context_manager=None, trainer=None, pattern_resolver=None):
        self.context_manager = context_manager
        self.pattern_resolver = pattern_resolver or IntentPatternResolver()
        self._last_command_cache: dict[str, str] = {}

    def route(self, text: str, *, sender: str | None = None) -> Optional[object]:
        normalized = self._normalize(text)
        if not normalized:
            raise ValueError('Pesan tidak boleh kosong.')

        command = self._try_parse_command(normalized)
        if command is not None:
            if sender:
                self._last_command_cache[sender] = getattr(command, 'command', '')
            return command

        resolved = self.pattern_resolver.resolve(normalized)
        if resolved is not None:
            command_name = self._resolved_command_name(resolved)
            if command_name:
                command = self._create_command_from_text(
                    command_name,
                    text,
                    parameter=resolved.get("parameter"),
                    parameter_type=resolved.get("parameter_type"),
                )
                if sender:
                    self._last_command_cache[sender] = command_name
                return command

        raise ValueError('Perintah tidak dikenali. Gunakan perintah yang terdaftar; sistem tidak menebak intent.')

    @staticmethod
    def _normalize(text: str) -> str:
        return ' '.join(str(text or '').strip().lower().split())

    @staticmethod
    def _try_parse_command(text: str):
        try:
            command = parse_command(text)
            if command.command in SUPPORTED_COMMANDS or command.command in {
                'menu', 'help', 'bantuan', 'logout', 'create', 'read', 'update', 'delete',
            }:
                return command
        except (ValueError, TypeError):
            pass
        return None

    @staticmethod
    def _resolved_command_name(result: dict) -> str | None:
        action = str(result.get('action') or '').strip().lower()
        operation = str(result.get('operation') or '').strip().upper()
        entity = str(result.get('entity') or '').strip().lower()
        if action == 'laporan':
            mapping = {
                'penjualan': 'laporan penjualan', 'pengiriman': 'laporan pengiriman',
                'produksi': 'laporan produksi', 'piutang': 'laporan piutang',
                'invoice': 'invoice report', 'pembayaran': 'list belum pembayaran',
            }
            return mapping.get(entity)
        return {'CREATE':'create','READ':'read','UPDATE':'update','DELETE':'delete'}.get(operation)

    @staticmethod
    def _create_command_from_text(
        cmd_name: str,
        original_text: str,
        parameter: str | None = None,
        parameter_type: str | None = None,
    ):
        from src.whatsapp.command_parser import WhatsAppCommand
        parameter = None
        parameter_type = None
        normalized = original_text.strip()
        prefix = cmd_name.lower()
        if normalized.lower().startswith(prefix):
            rest = normalized[len(cmd_name):].strip()
            if rest:
                parameter = rest
                parameter_type = 'today' if rest.lower() == 'hari ini' else 'text'
        return WhatsAppCommand(command=cmd_name, raw_text=original_text, parameter=parameter, parameter_type=parameter_type)
