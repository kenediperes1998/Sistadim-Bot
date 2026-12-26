# /home/nitesane98/Documents/Sistadim-ERP/src/actions/context.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class ExecutionContext:
    """Security identity and execution context for an action request.

    Separation of concerns:
    - user_id: authentication + authorization (from FastAPI middleware)
    - conversation_id: OpenClaw conversation tracking
    - request_id: idempotency + tracing (must be unique per action)
    - channel: transport/delivery (whatsapp, web, webchat)
    """

    request_id: str
    conversation_id: str
    user_id: str
    channel: str
    timestamp: datetime

    @classmethod
    def create(
        cls,
        *,
        request_id: str,
        conversation_id: str,
        user_id: str,
        channel: str,
    ) -> ExecutionContext:
        return cls(
            request_id=request_id,
            conversation_id=conversation_id,
            user_id=user_id,
            channel=channel,
            timestamp=datetime.now(timezone.utc),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "conversation_id": self.conversation_id,
            "user_id": self.user_id,
            "channel": self.channel,
            "timestamp": self.timestamp.isoformat(),
        }


__all__ = ["ExecutionContext"]