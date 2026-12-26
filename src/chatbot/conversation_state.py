# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/conversation_state.py
from __future__ import annotations

from enum import Enum


class ConversationState(str, Enum):
    NEW = "NEW"
    WAITING_ACCOUNT = "WAITING_ACCOUNT"
    WAITING_USERNAME = "WAITING_USERNAME"
    WAITING_PASSWORD = "WAITING_PASSWORD"
    WAITING_LOGIN_CONFIRM_PASSWORD = "WAITING_LOGIN_CONFIRM_PASSWORD"
    WAITING_REGISTER_NAMA = "WAITING_REGISTER_NAMA"
    WAITING_REGISTER_USERNAME = "WAITING_REGISTER_USERNAME"
    WAITING_REGISTER_PASSWORD = "WAITING_REGISTER_PASSWORD"
    WAITING_REGISTER_JABATAN = "WAITING_REGISTER_JABATAN"
    WAITING_REGISTER_WA = "WAITING_REGISTER_WA"
    WAITING_REGISTER_CONFIRM = "WAITING_REGISTER_CONFIRM"
    AUTHENTICATED = "AUTHENTICATED"
    ACTIVE = "ACTIVE"
    ENDED = "ENDED"


class ConversationStateManager:
    def __init__(self) -> None:
        self._states: dict[str, ConversationState] = {}

    def get(self, sender: str) -> ConversationState:
        return self._states.get(str(sender).strip(), ConversationState.NEW)

    def set(self, sender: str, state: ConversationState | str) -> ConversationState:
        value = ConversationState(state)
        self._states[str(sender).strip()] = value
        return value

    def clear(self, sender: str) -> None:
        self._states.pop(str(sender).strip(), None)

    def all(self) -> dict[str, ConversationState]:
        return dict(self._states)