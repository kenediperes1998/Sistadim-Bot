# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/conversation_context.py



from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class ConversationTurn:
    role: str
    text: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    intent: str | None = None
    command: str | None = None


@dataclass
class ConversationContext:
    sender: str
    max_turns: int = 12
    turns: list[ConversationTurn] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)
    last_intent: str | None = None
    last_command: str | None = None

    def add_user(self, text: str) -> None:
        self._add(ConversationTurn(role="user", text=str(text)))

    def add_assistant(self, text: str, *, intent: str | None = None, command: str | None = None) -> None:
        self._add(ConversationTurn(role="assistant", text=str(text), intent=intent, command=command))

    def remember(self, key: str, value: Any) -> None:
        if key:
            self.facts[str(key)] = value

    def forget(self, key: str) -> None:
        self.facts.pop(str(key), None)

    def _add(self, turn: ConversationTurn) -> None:
        self.turns.append(turn)
        if len(self.turns) > self.max_turns:
            del self.turns[:-self.max_turns]

    def as_messages(self) -> list[dict[str, str]]:
        return [{"role": t.role, "text": t.text} for t in self.turns]

    def summary(self) -> dict[str, Any]:
        return {
            "sender": self.sender,
            "turns": self.as_messages(),
            "facts": dict(self.facts),
            "last_intent": self.last_intent,
            "last_command": self.last_command,
        }