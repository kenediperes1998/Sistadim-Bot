# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/memory.py
from __future__ import annotations

from datetime import datetime
from threading import RLock
from typing import Any


class MemoryManager:
    """Short-lived conversational context.

    ``dB_chat_log`` is a communication/audit table, not a memory table.
    Its schema does not contain ``sender``, ``memory`` or ``updated_at``;
    therefore this manager deliberately does not write memory to that sheet.
    Persistent chat logging remains the responsibility of the chat-log path
    using the real A schema.
    """

    def __init__(self):
        self._cache: dict[str, dict[str, Any]] = {}
        self._lock = RLock()

    def get_user_memory(self, sender: str) -> dict[str, Any]:
        sender = str(sender or "").strip()
        if not sender:
            return {}

        with self._lock:
            memory = self._cache.get(sender)
            if memory is None:
                now = datetime.now().isoformat()
                memory = {
                    "first_seen": now,
                    "last_active": now,
                    "name": None,
                    "role": None,
                    "preferences": {},
                    "last_order": None,
                    "context": {},
                    "total_interactions": 0,
                }
                self._cache[sender] = memory
            return memory

    def update_memory(self, sender: str, updates: dict[str, Any]) -> None:
        sender = str(sender or "").strip()
        if not sender:
            return

        with self._lock:
            memory = self.get_user_memory(sender)
            for key, value in (updates or {}).items():
                if key in {"preferences", "context"} and isinstance(value, dict):
                    memory.setdefault(key, {}).update(value)
                else:
                    memory[key] = value
            memory["last_active"] = datetime.now().isoformat()

    def clear_memory(self, sender: str) -> None:
        sender = str(sender or "").strip()
        if not sender:
            return
        with self._lock:
            self._cache.pop(sender, None)
