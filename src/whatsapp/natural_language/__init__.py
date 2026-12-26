# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/natural_language/__init__.py
"""Natural-language command parsing for the WhatsApp interface."""
from .intent_parser import IntentParser, ParsedIntent
from .command_mapper import CommandMapper, MappedCommand, NaturalLanguageResolver

__all__ = ["IntentParser", "ParsedIntent", "CommandMapper", "MappedCommand", "NaturalLanguageResolver"]
