# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/message_normalizer.py

from __future__ import annotations

from dataclasses import replace

from src.chatbot.message_parser import IncomingMessage


class MessageNormalizer:
    """
    Menormalisasi incoming WhatsApp message sebelum diproses
    oleh command router / AI intent parser.

    Tanggung jawab:
    - memastikan object IncomingMessage valid
    - membersihkan whitespace pada sender dan text
    - menormalisasi format nomor WhatsApp
    - mempertahankan message metadata
    """

    def normalize(
        self,
        message: IncomingMessage,
    ) -> IncomingMessage:
        if not isinstance(message, IncomingMessage):
            raise TypeError(
                "Message harus berupa IncomingMessage."
            )

        sender = self._normalize_sender(message.sender)
        text = self._normalize_text(message.text)

        return replace(
            message,
            sender=sender,
            text=text,
        )

    @staticmethod
    def _normalize_sender(sender: str) -> str:
        sender = str(sender or "").strip()

        if not sender:
            return ""

        # Hilangkan karakter pemisah umum.
        sender = (
            sender
            .replace(" ", "")
            .replace("-", "")
            .replace("(", "")
            .replace(")", "")
        )

        return sender

    @staticmethod
    def _normalize_text(text: str) -> str:
        return " ".join(
            str(text or "").strip().split()
        )