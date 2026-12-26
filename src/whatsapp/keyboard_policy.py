# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/keyboard_policy.py
"""Policy: map hasil handler backend → Reply (Opsi B, hybrid).

Aturan pemilihan kind (data-driven dari jumlah item menu):

    n = 1–3   → kind="buttons"   (Reply Buttons native, maks 3)
    n = 4–10  → kind="list"      (List Message native, maks 10 row)
    n > 10    → kind="text"      (fallback keyboard bernomor)

Selain menu, satu set kondisi status-driven ikut di-resolve ke
kind="buttons" (2 atau 1 tombol):

    status == "CRUD_DELETE_CONFIRM"  → YA / TIDAK
    marker "KONFIRMASI REGISTRASI"    → SIMPAN / BATAL
    marker "Apakah Anda sudah memiliki akun?" → YA / TIDAK
    status == "PROMPT" + context.action       → "Batal"

Sumber kebenaran marker (PERSIS dari codebase):
    * src/ui/templates.py
    * src/whatsapp/entity_recommendations.py
    * src/whatsapp/command_handler.py (kontrak status)
"""
from __future__ import annotations

import logging
import re
from typing import Any

from src.whatsapp.interactive import (
    Keyboard,
    ListRow,
    ListSection,
    Reply,
    ReplyButton,
)

logger = logging.getLogger(__name__)


# ============================================================
# Marker
# ============================================================
_MK_MAIN_MENU = "*MENU UTAMA*"
_MK_OPERATIONAL = "*INPUT DATA OPERASIONAL*"
_MK_CRUD_MASTER = "*KELOLA DATA MASTER*"
_MK_WELCOME = "Apakah Anda sudah memiliki akun?"
_MK_REG_CONFIRM = "KONFIRMASI REGISTRASI"

_MK_REPORT_MENUS: tuple[str, ...] = (
    "*LIHAT DATA LAPORAN*",
)

_MK_KELOLA_MENUS: tuple[str, ...] = (
    "*KELOLA DATA LAPORAN*",
    "*KELOLA DATA (UPDATE)*",
)

_MK_HAPUS_MENUS: tuple[str, ...] = (
    "*HAPUS DATA LAPORAN*",
    "*HAPUS DATA (DELETE)*",
)


# ============================================================
# Parsing item menu + body
# ============================================================
_NUMBER_EMOJI_10 = {"\U0001F51F", "🔟"}
_TRAILING_MARK_RE = re.compile(r"\s*[✅ℹ️]+\s*$")
_NOTE_LINE_RE = re.compile(r"^\s*└")
_PROMPT_LINE_RE = re.compile(r"^\s*💡\s*\*?\s*Balas", re.IGNORECASE)
_BLANK_COLLAPSE_RE = re.compile(r"\n{3,}")


def _extract_digits(token: str) -> str | None:
    raw = str(token or "").strip().rstrip(".:,;!?")
    if not raw:
        return None
    if raw in _NUMBER_EMOJI_10:
        return "10"
    cleaned = raw.replace("\ufe0f", "").replace("\u20e3", "")
    if cleaned.isdigit() and 1 <= len(cleaned) <= 3:
        return cleaned
    return None


def _parse_menu_items(message: str) -> tuple[str, list[tuple[str, str, str]]]:
    """Return (clean_body, [(id, title, description)]).

    Baris item (`<n>.` atau emoji-digit), note `└ _..._`, dan prompt
    `💡 *Balas:*...` dibuang dari body → agar keyboard tidak
    menduplikasi isi menu.
    """
    items: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    kept: list[str] = []
    current: int | None = None

    for line in str(message or "").splitlines():
        stripped = line.strip()
        if not stripped:
            kept.append(line)
            continue

        if _NOTE_LINE_RE.match(stripped) and current is not None:
            note = stripped[1:].strip().strip("_").strip()
            if note:
                i_, t_, _ = items[current]
                items[current] = (i_, t_, note)
            continue

        if _PROMPT_LINE_RE.match(line):
            continue

        parts = stripped.split(maxsplit=1)
        if len(parts) >= 2:
            num = _extract_digits(parts[0])
            if num is not None and num not in seen:
                title = _TRAILING_MARK_RE.sub("", parts[1]).strip()
                if title:
                    seen.add(num)
                    items.append((num, title, ""))
                    current = len(items) - 1
                    continue

        kept.append(line)

    clean_body = _BLANK_COLLAPSE_RE.sub("\n\n", "\n".join(kept)).strip()
    return clean_body, items


# ============================================================
# Builder Reply berdasarkan jumlah item
# ============================================================
def _menu_reply(
    clean_body: str,
    items: list[tuple[str, str, str]],
    *,
    source: str,
) -> Reply:
    n = len(items)
    if 1 <= n <= 3:
        buttons = tuple(ReplyButton(i, t) for i, t, _ in items)
        return Reply.from_buttons(clean_body, buttons, source=source)
    if 4 <= n <= 10:
        rows = tuple(
            ListRow(id=i, title=t, description=d)
            for i, t, d in items
        )
        section = ListSection(title="", rows=rows)
        return Reply.from_list(
            clean_body, (section,),
            button_text="Pilih", source=source,
        )
    # n > 10 → keyboard bernomor
    keyboard = Keyboard.from_pairs((i, t) for i, t, _ in items)
    return Reply.text(clean_body, keyboard=keyboard, source=source)


def _contains_any(message: str, markers: tuple[str, ...]) -> bool:
    return any(m in message for m in markers)


# ============================================================
# Resolver
# ============================================================
def resolve_reply(
    result: Any,
    *,
    context: dict[str, Any] | None = None,
) -> Reply:
    """Map hasil handler → Reply. Selalu return objek, tidak raise."""
    if not isinstance(result, dict):
        return Reply.text(str(result or ""))

    status = str(result.get("status") or "").strip().upper()
    message = str(result.get("message") or "")

    # ---------------- Status-driven: always buttons ----------------
    if status == "CRUD_DELETE_CONFIRM":
        return Reply.from_buttons(
            message,
            (ReplyButton("YA", "Ya, Hapus"),
             ReplyButton("TIDAK", "Batal")),
            source="crud_delete_confirm",
        )

    if _MK_REG_CONFIRM in message:
        return Reply.from_buttons(
            message,
            (ReplyButton("SIMPAN", "Simpan"),
             ReplyButton("BATAL", "Batal")),
            source="registration_confirm",
        )

    if _MK_WELCOME in message:
        return Reply.from_buttons(
            message,
            (ReplyButton("YA", "Ya, Login"),
             ReplyButton("TIDAK", "Daftar Baru")),
            source="onboarding_welcome",
        )

    if status == "PROMPT" and context and context.get("action"):
        action = str(context.get("action") or "")
        return Reply.from_buttons(
            message,
            (ReplyButton("batal", "Batal"),),
            source=f"wizard:{action}",
        )

    # ---------------- Menu statis: pilih kind by item count ----------
    if (
        _MK_MAIN_MENU in message
        or _MK_OPERATIONAL in message
        or _MK_CRUD_MASTER in message
        or _contains_any(message, _MK_REPORT_MENUS)
        or _contains_any(message, _MK_KELOLA_MENUS)
        or _contains_any(message, _MK_HAPUS_MENUS)
    ):
        clean_body, items = _parse_menu_items(message)
        # Tentukan source label untuk observability.
        if _MK_MAIN_MENU in message:
            src = "main_menu"
        elif _MK_OPERATIONAL in message:
            src = "operational_menu"
        elif _MK_CRUD_MASTER in message:
            src = "crud_menu"
        elif _contains_any(message, _MK_REPORT_MENUS):
            src = "report_menu"
        elif _contains_any(message, _MK_KELOLA_MENUS):
            src = "kelola_menu"
        else:
            src = "hapus_menu"
        return _menu_reply(clean_body, items, source=src)

    # ---------------- Default: teks tanpa keyboard ----------------
    return Reply.text(message, source=f"text:{status}" if status else "text")


# Alias kompatibilitas (nama lama).
resolve_keyboard = resolve_reply


__all__ = ["resolve_reply", "resolve_keyboard"]