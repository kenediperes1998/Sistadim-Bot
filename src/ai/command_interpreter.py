# /home/nitesane98/Documents/Sistadim-ERP/src/ai/command_interpreter.py
from __future__ import annotations

from src.ai.response_validator import ALLOWED_INTENTS, AIResponseValidationError, validate_ai_result
from src.whatsapp.command_parser import WhatsAppCommand

class CommandInterpreter:
    def interpret(self, result: dict) -> WhatsAppCommand:
        result = validate_ai_result(result)
        intent = result["intent"]
        command = ALLOWED_INTENTS.get(intent)
        if intent in {"unknown", "clarification", "greeting"} or not command:
            raise AIResponseValidationError("AI belum menghasilkan command yang dapat dijalankan.")
        return WhatsAppCommand(
            command=command,
            parameter=result.get("parameter"),
            parameter_type=result.get("parameter_type"),
            entity=result.get("entity"),
            record_id=result.get("record_id"),
            data=result.get("data"),
        )
