# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/interactive.py
"""Custom Reply primitives untuk ChatBot-MPA.

Mode hybrid (Opsi B):
  - kind="buttons" : Reply Buttons WhatsApp (maks 3 tombol/baris).
  - kind="list"    : List Message WhatsApp (maks 10 row total).
  - kind="text"    : Fallback keyboard bernomor (untuk > 10 item, atau
                     saat provider OpenWA tidak mendukung endpoint
                     /messages/send-buttons maupun /messages/send-list).

Kontrak publik:
    ReplyButton, ListRow, ListSection,
    KeyboardButton, KeyboardRow, Keyboard, build_keyboard_text,
    Reply
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

# Batas sesuai WhatsApp Cloud API.
MAX_BUTTONS = 3
MAX_LIST_ROWS = 10
MAX_BUTTON_TEXT = 20
MAX_ROW_TITLE = 24
MAX_ROW_DESC = 72
MAX_KEYBOARD_ROWS = 50


# ---------------- Buttons / List (native WhatsApp) ----------------
@dataclass(frozen=True)
class ReplyButton:
    id: str
    text: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", str(self.id).strip())
        object.__setattr__(
            self, "text", str(self.text).strip()[:MAX_BUTTON_TEXT]
        )


@dataclass(frozen=True)
class ListRow:
    id: str
    title: str
    description: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", str(self.id).strip())
        object.__setattr__(
            self, "title", str(self.title).strip()[:MAX_ROW_TITLE]
        )
        object.__setattr__(
            self,
            "description",
            str(self.description or "").strip()[:MAX_ROW_DESC],
        )


@dataclass(frozen=True)
class ListSection:
    title: str
    rows: tuple[ListRow, ...] = field(default_factory=tuple)


# ---------------- Keyboard (fallback teks bernomor) ----------------
@dataclass(frozen=True)
class KeyboardButton:
    id: str
    text: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", str(self.id).strip())
        object.__setattr__(self, "text", str(self.text).strip())


@dataclass(frozen=True)
class KeyboardRow:
    buttons: tuple[KeyboardButton, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Keyboard:
    rows: tuple[KeyboardRow, ...] = field(default_factory=tuple)
    placeholder: str = "Balas dengan nomor pilihan."

    @classmethod
    def from_pairs(cls, pairs: Iterable[tuple[str, str]]) -> "Keyboard":
        buttons = tuple(KeyboardButton(i, t) for i, t in pairs)
        if not buttons:
            return cls(rows=())
        return cls(rows=(KeyboardRow(buttons=buttons),))

    @classmethod
    def from_rows(
        cls, rows: Iterable[Iterable[tuple[str, str]]]
    ) -> "Keyboard":
        built: list[KeyboardRow] = []
        for row in rows:
            buttons = tuple(KeyboardButton(i, t) for i, t in row)
            if buttons:
                built.append(KeyboardRow(buttons=buttons))
        return cls(rows=tuple(built))


def build_keyboard_text(body: str, keyboard: Keyboard) -> str:
    """Render keyboard menjadi pesan teks WhatsApp."""
    lines: list[str] = [str(body or "").rstrip()]
    shown = 0
    for row in keyboard.rows:
        for btn in row.buttons:
            if shown >= MAX_KEYBOARD_ROWS:
                break
            lines.append(f"{btn.id}. {btn.text}")
            shown += 1
        if shown >= MAX_KEYBOARD_ROWS:
            break
    if keyboard.placeholder:
        lines.append("")
        lines.append(keyboard.placeholder)
    return "\n".join(lines).rstrip()


# ---------------- Reply (hasil akhir policy) ----------------
@dataclass(frozen=True)
class Reply:
    """Hasil kebijakan dispatch → siap dikirim oleh WhatsAppSender."""
    kind: str                       # "buttons" | "list" | "text"
    body: str
    buttons: tuple[ReplyButton, ...] = field(default_factory=tuple)
    button_text: str = "Pilih"
    sections: tuple[ListSection, ...] = field(default_factory=tuple)
    keyboard: Keyboard | None = None
    source: str = ""

    @classmethod
    def text(
        cls, body: str, *, keyboard: Keyboard | None = None,
        source: str = "",
    ) -> "Reply":
        return cls(
            kind="text", body=str(body or ""),
            keyboard=keyboard, source=source,
        )

    @classmethod
    def from_buttons(
        cls, body: str, buttons: Iterable[ReplyButton], *,
        source: str = "",
    ) -> "Reply":
        return cls(
            kind="buttons", body=str(body or ""),
            buttons=tuple(buttons)[:MAX_BUTTONS], source=source,
        )

    @classmethod
    def from_list(
        cls, body: str, sections: Iterable[ListSection], *,
        button_text: str = "Pilih", source: str = "",
    ) -> "Reply":
        return cls(
            kind="list", body=str(body or ""),
            button_text=str(button_text or "Pilih")[:MAX_BUTTON_TEXT],
            sections=tuple(sections), source=source,
        )


__all__ = [
    "ReplyButton", "ListRow", "ListSection",
    "KeyboardButton", "KeyboardRow", "Keyboard", "build_keyboard_text",
    "Reply",
    "MAX_BUTTONS", "MAX_LIST_ROWS", "MAX_BUTTON_TEXT",
    "MAX_ROW_TITLE", "MAX_ROW_DESC", "MAX_KEYBOARD_ROWS",
]
