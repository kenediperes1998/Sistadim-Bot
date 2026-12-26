# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/message_parser.py

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IncomingMessage:
    message_id: str
    sender: str
    text: str
    timestamp: str = ""
    message_type: str = "text"
    metadata: dict | None = None


class MessageParser:
    def parse(self, payload) -> IncomingMessage:
        if not isinstance(payload, dict):
            raise TypeError("Payload harus dictionary.")

        msg = payload.get("message")

        if isinstance(msg, str):
            return IncomingMessage(
                str(payload.get("message_id", "")),
                str(payload.get("sender") or payload.get("from") or ""),
                msg,
                str(payload.get("timestamp") or ""),
                "text",
                payload,
            )

        if isinstance(msg, dict):
            return IncomingMessage(
                str(
                    msg.get("id")
                    or payload.get("message_id")
                    or ""
                ),
                str(
                    msg.get("from")
                    or msg.get("sender")
                    or payload.get("sender")
                    or payload.get("from")
                    or ""
                ),
                str(
                    msg.get("text")
                    or msg.get("body")
                    or ""
                ),
                str(
                    msg.get("timestamp")
                    or payload.get("timestamp")
                    or ""
                ),
                str(msg.get("type") or "text"),
                payload,
            )

        raise TypeError("Message WhatsApp tidak valid.")