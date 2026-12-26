# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/sender.py
from __future__ import annotations

import hashlib
import logging
import time
from typing import Any

from src.models.output import OutputResponse
from src.whatsapp.interactive import (
    Reply,
    build_keyboard_text,
)

logger = logging.getLogger(__name__)


MAX_MESSAGE_CHARS = 4000
DEDUP_WINDOW_SECONDS = 2.0
_DEDUP_CACHE_MAX = 4096


def chunk_message(text: str, limit: int = MAX_MESSAGE_CHARS) -> list[str]:
    """Pecah pesan panjang menjadi segmen <= limit, idealnya di batas baris."""
    text = str(text or "")
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        cut = remaining.rfind("\n", 0, limit)
        if cut <= 0:
            cut = remaining.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        chunks.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip("\n")
    if remaining.strip():
        chunks.append(remaining)
    return chunks


class WhatsAppSender:
    """Dispatch Reply ke WhatsAppClient (hybrid: buttons/list/text)."""

    def __init__(self, client=None):
        self.client = client
        self._last_sent: dict[tuple[str, str], float] = {}

    # ---------------- Dedup ----------------
    def _digest(self, recipient: str, content: str) -> tuple[str, str]:
        return (
            str(recipient),
            hashlib.sha256(
                content.encode("utf-8", errors="ignore")
            ).hexdigest(),
        )

    def _mark_sent(self, key: tuple[str, str]) -> None:
        if len(self._last_sent) >= _DEDUP_CACHE_MAX:
            self._last_sent.clear()
        self._last_sent[key] = time.monotonic()

    def _is_duplicate(self, key: tuple[str, str]) -> bool:
        now = time.monotonic()
        previous = self._last_sent.get(key)
        if previous is None or (now - previous) >= DEDUP_WINDOW_SECONDS:
            return False
        return True

    # ---------------- Text send ----------------
    def send(self, recipient_or_response, message=None):
        if message is None:
            if not isinstance(recipient_or_response, OutputResponse):
                raise TypeError(
                    "Response WhatsApp harus berupa OutputResponse."
                )
            return recipient_or_response.content

        if self.client is None:
            raise ValueError("WhatsApp client belum dikonfigurasi.")

        content = str(message or "")
        key = self._digest(str(recipient_or_response), content)
        if self._is_duplicate(key):
            return {"deduplicated": True}
        self._mark_sent(key)

        parts = chunk_message(content)
        result = None
        for part in parts:
            result = self.client.send_message(recipient_or_response, part)
        return result

    # ---------------- Hybrid dispatch ----------------
    def send_reply(self, recipient: str, reply: Any) -> dict:
        """Dispatch Reply → buttons / list / text (dengan fail-soft)."""
        if self.client is None:
            raise ValueError("WhatsApp client belum dikonfigurasi.")

        kind = str(getattr(reply, "kind", "") or "")
        body = str(getattr(reply, "body", "") or "")

        if kind == "buttons":
            buttons = list(getattr(reply, "buttons", ()) or ())
            if buttons:
                sig = "|".join(str(getattr(b, "id", "")) for b in buttons)
                key = self._digest(recipient, f"BTN|{body}|{sig}")
                if self._is_duplicate(key):
                    return {"deduplicated": True}
                self._mark_sent(key)
                return self.client.send_buttons(recipient, body, buttons)
            return self.send(recipient, body)

        if kind == "list":
            sections = list(getattr(reply, "sections", ()) or ())
            button_text = str(getattr(reply, "button_text", "Pilih") or "Pilih")
            if sections:
                row_ids: list[str] = []
                for s in sections:
                    for r in (getattr(s, "rows", ()) or ()):
                        row_ids.append(str(getattr(r, "id", "")))
                key = self._digest(
                    recipient, f"LST|{body}|{'|'.join(row_ids)}"
                )
                if self._is_duplicate(key):
                    return {"deduplicated": True}
                self._mark_sent(key)
                return self.client.send_list(
                    recipient, body, button_text, sections
                )
            return self.send(recipient, body)

        # kind == "text" atau default
        keyboard = getattr(reply, "keyboard", None)
        if keyboard is not None and getattr(keyboard, "rows", ()):
            text = build_keyboard_text(body, keyboard)
            return self.send(recipient, text)
        if body:
            return self.send(recipient, body)
        return {"skipped": True, "reason": "empty_body"}


__all__ = ["WhatsAppSender", "chunk_message", "MAX_MESSAGE_CHARS"]