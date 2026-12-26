# /home/nitesane98/Documents/Sistadim-ERP/src/actions/tokens.py
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)


class ConfirmationStore:
    """Confirmation token store.

    NOTE: store ini IN-MEMORY (hilang saat server restart). Durable store
    (Apps Script worksheet) belum tersedia -> MIGRATION PLAN untuk production.
    Token berlaku selama _EXPIRY_SECONDS lalu dianggap invalid.
    """

    _EXPIRY_SECONDS = 600

    def __init__(self) -> None:
        self._tokens: dict[str, dict[str, Any]] = {}

    def put(
        self,
        token: str,
        *,
        user_id: str,
        action: str,
        parameters: dict[str, Any],
        summary: str,
        conversation_id: str = "",
    ) -> None:
        self._tokens[token] = {
            "user_id": user_id,
            "action": action,
            "parameters": parameters,
            "summary": summary,
            "conversation_id": conversation_id,
            "created_at": datetime.now(timezone.utc),
        }

    def get(self, token: str) -> dict[str, Any] | None:
        record = self._tokens.get(token)
        if not record:
            return None
        created = record.get("created_at")
        if created and (
            datetime.now(timezone.utc) - created
            > timedelta(seconds=self._EXPIRY_SECONDS)
        ):
            self._tokens.pop(token, None)
            return None
        return record

    def pop(self, token: str) -> dict[str, Any] | None:
        return self._tokens.pop(token, None)


__all__ = ["ConfirmationStore"]