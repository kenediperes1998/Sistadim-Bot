# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/context_manager.py


from __future__ import annotations

from threading import RLock

from src.chatbot.conversation_context import ConversationContext


class ConversationContextManager:
    """Short-term conversational memory.

    This is context learning, not model training. It keeps recent turns and
    explicit facts per WhatsApp sender while the backend process is alive.
    No new Google Sheets dataset is introduced.
    """

    def __init__(self, max_turns: int = 12) -> None:
        self.max_turns = max_turns
        self._contexts: dict[str, ConversationContext] = {}
        self._lock = RLock()

    def get(self, sender: str) -> ConversationContext:
        key = str(sender or "").strip()
        if not key:
            raise ValueError("sender wajib diisi.")
        with self._lock:
            context = self._contexts.get(key)
            if context is None:
                context = ConversationContext(sender=key, max_turns=self.max_turns)
                self._contexts[key] = context
            return context

    def record_user(self, sender: str, text: str) -> ConversationContext:
        context = self.get(sender)
        with self._lock:
            context.add_user(text)
        return context

    def record_assistant(self, sender: str, text: str, *, intent: str | None = None, command: str | None = None) -> ConversationContext:
        context = self.get(sender)
        with self._lock:
            context.add_assistant(text, intent=intent, command=command)
            context.last_intent = intent or context.last_intent
            context.last_command = command or context.last_command
        return context

    def clear(self, sender: str) -> None:
        with self._lock:
            self._contexts.pop(str(sender or "").strip(), None)

    def snapshot(self, sender: str) -> dict:
        return self.get(sender).summary()

ContextManager = ConversationContextManager
