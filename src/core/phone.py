# /home/nitesane98/Documents/Sistadim-ERP/src/core/phone.py
from __future__ import annotations

import re


def is_lid(value: str | None) -> bool:
    return str(value or "").strip().lower().endswith("@lid")


def normalize_whatsapp_phone(value) -> str:
    """Canonicalize WhatsApp phone values, including Sheets numeric .0 values."""
    raw = str(value or "").strip()
    if not raw or is_lid(raw):
        return ""
    raw = re.sub(r"@(c\.us|s\.whatsapp\.net)$", "", raw, flags=re.I)
    if re.fullmatch(r"\+?62\d+\.0", raw):
        raw = raw[:-2]
    digits = "".join(ch for ch in raw if ch.isdigit())
    if not digits:
        return ""
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits
    return digits


def resolve_identity_phone(
    *,
    phone_number=None,
    sender=None,
    provider_sender=None,
) -> str:
    """Resolve the canonical phone number from webhook identity fields.

    Auto-login WhatsApp memakai nomor sebagai identitas (bukan password).
    Fungsi ini hanya mengembalikan nomor bila nilainya memang nomor telepon:
    JID grup (``@g.us``) dan privacy ID ``@lid`` yang belum di-resolve
    sengaja diabaikan agar identitas tidak ditebak.
    """
    for value in (phone_number, sender, provider_sender):
        text = str(value or "").strip()
        if not text or is_lid(text) or text.lower().endswith("@g.us"):
            continue
        normalized = normalize_whatsapp_phone(text)
        if normalized:
            return normalized
    return ""
