# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/command_parser.py
"""Deprecated compatibility shim untuk src.whatsapp.command_parser.

Riwayat: sebelumnya modul ini menduplikasi WhatsAppCommand, VALID_COMMANDS,
PARAMETER_COMMANDS, _normalize_message, _parse_parameter, parse_command
dengan perilaku yang BERBEDA dari src/whatsapp/command_parser.py
(lihat temuan audit D-01). Duplikasi ini dihilangkan dengan menjadikan
modul canonical (src.whatsapp.command_parser) sebagai satu-satunya
sumber perilaku parser.

Modul ini tetap ada agar import lama tidak putus. Semua simbol
di-reekspor dari modul canonical.
"""
from __future__ import annotations

from src.whatsapp.command_parser import (
    PARAMETER_COMMANDS,
    VALID_COMMANDS,
    WhatsAppCommand,
    _normalize_message,
    _parse_parameter,
    is_crud_command,
    is_report_command,
    parse_command,
)

__all__ = [
    "WhatsAppCommand",
    "VALID_COMMANDS",
    "PARAMETER_COMMANDS",
    "parse_command",
    "is_report_command",
    "is_crud_command",
]