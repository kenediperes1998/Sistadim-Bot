# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/slot_filler.py
"""L3 — Slot filling untuk NLU SISTADIM.

Mengekstrak slot dari teks + melengkapi dari ConversationContext.

Constraint:
    - TIDAK memanggil gateway.
    - Daftar sheet/produk nyata disediakan pemanggil (dari cache Redis).
    - Bila slot wajib kurang dan tidak bisa diisi, tandai missing
      (bukan menebak).

[FIX-AUDIT-19] Regex plat nomor diperketat.
[FIX-AUDIT-20] Hapus `import nt` (modul non-stdlib yang memblok import
    di Linux). Hapus duplikat `_fill_vehicle` — definisi pertama
    (dengan pengecekan keyword) sebelumnya ter-shadow oleh definisi
    kedua. Sekarang hanya satu definisi, mempertahankan pengecekan
    keyword agar tidak salah tangkap "A 1 B".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Iterable

from src.ai.nlu.normalizer import NormalizedText, Normalizer


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------
@dataclass
class NLUSlots:
    intent: str | None = None
    entity: str | None = None
    date: date | None = None
    date_preset: str | None = None
    sheet: str | None = None
    product: str | None = None
    vehicle: str | None = None
    shift: str | None = None
    status: str | None = None
    parameter_type: str | None = None
    missing: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Regex slot
# ---------------------------------------------------------------------------
_PLAT_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"([A-Z]{1,2})\s*(\d{1,4})\s*([A-Z]{0,3})"
    r"(?![A-Za-z0-9])",
)

_SHIFT_RE = re.compile(r"\b(?:shift|s)\s*([123])\b", re.IGNORECASE)
_MESIN_RE = re.compile(r"\b(?:mesin|m)\s*([123])\b", re.IGNORECASE)
_STATUS_RE = re.compile(
    r"\b(lunas|belum\s+lunas|belum\s+bayar|overdue|jatuh\s+tempo|hold|validated)\b",
    re.IGNORECASE,
)
_LATEST_RE = re.compile(r"\b(\d{1,3})\s+(?:data\s+)?terakhir\b", re.IGNORECASE)
_MONTH_YYYY_RE = re.compile(r"\bbulan\s+(\d{1,2})[/-](\d{4})\b", re.IGNORECASE)
_YEAR_RE = re.compile(r"\btahun\s+(\d{4})\b", re.IGNORECASE)


class SlotFiller:
    def __init__(
        self,
        *,
        normalizer: Normalizer | None = None,
        known_sheets: Iterable[str] | None = None,
        known_products: Iterable[str] | None = None,
    ):
        self._normalizer = normalizer or Normalizer()
        self._sheets = tuple(str(s).strip() for s in (known_sheets or ()) if str(s).strip())
        self._products = tuple(str(p).strip() for p in (known_products or ()) if str(p).strip())

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def fill(
        self,
        text: str | NormalizedText,
        *,
        context: dict[str, Any] | None = None,
        intent_hint: str | None = None,
    ) -> NLUSlots:
        nt = text if isinstance(text, NormalizedText) else self._normalizer.normalize(text)
        slots = NLUSlots()

        if intent_hint:
            slots.intent = intent_hint

        self._fill_date(nt, slots)
        self._fill_sheet(nt, slots)
        self._fill_product(nt, slots)
        self._fill_vehicle(nt, slots)
        self._fill_shift(nt, slots)
        self._fill_status(nt, slots)
        self._fill_parameter_type(nt, slots)
        self._fill_from_context(slots, context or {})
        self._mark_missing(slots, intent_hint)

        return slots

    # ------------------------------------------------------------------
    # Slot extraction
    # ------------------------------------------------------------------
    def _fill_date(self, nt: NormalizedText, slots: NLUSlots) -> None:
        explicit = self._normalizer.parse_date(nt.greeting_stripped)
        if explicit is not None:
            slots.date = explicit
            slots.date_preset = None
            slots.parameter_type = "date"
            return
        if nt.date_preset:
            slots.date_preset = nt.date_preset
            slots.parameter_type = nt.date_preset
            return
        if nt.date_offsets:
            offset = nt.date_offsets[0]
            slots.date = date.today() + timedelta(days=offset)
            slots.parameter_type = "date"
            slots.notes.append(f"date_from_offset:{offset}")

    def _fill_sheet(self, nt: NormalizedText, slots: NLUSlots) -> None:
        if not self._sheets:
            return
        haystack = nt.greeting_stripped
        best: tuple[str, int] | None = None
        for sheet in self._sheets:
            key = sheet.lower()
            if key in haystack:
                if best is None or len(key) > best[1]:
                    best = (sheet, len(key))
                continue
            for token in key.split():
                if len(token) >= 3 and token in haystack:
                    if best is None or len(key) > best[1]:
                        best = (sheet, len(key))
                    break
        if best:
            slots.sheet = best[0]

    def _fill_product(self, nt: NormalizedText, slots: NLUSlots) -> None:
        if not self._products:
            return
        haystack = nt.greeting_stripped
        best: tuple[str, int] | None = None
        for prod in self._products:
            key = prod.lower()
            if key in haystack:
                if best is None or len(key) > best[1]:
                    best = (prod, len(key))
                continue
            for token in key.split():
                if len(token) >= 4 and token in haystack:
                    if best is None or len(key) > best[1]:
                        best = (prod, len(key))
                    break
        if best:
            slots.product = best[0]

    def _fill_vehicle(self, nt: NormalizedText, slots: NLUSlots) -> None:
        raw = nt.raw.upper()
        # [FIX-AUDIT-20] Pertahankan pengecekan keyword agar "A 1 B"
        # (bukan plat) tidak salah ditangkap.
        if not re.search(r"\b(?:MOBIL|KENDARAAN|PLAT|NOMOR|NO)\b", raw):
            return
        m = _PLAT_RE.search(raw)
        if not m:
            return
        prefix, num, suffix = m.group(1), m.group(2), m.group(3)
        slots.vehicle = f"{prefix} {num} {suffix}".strip()

    def _fill_shift(self, nt: NormalizedText, slots: NLUSlots) -> None:
        m = _SHIFT_RE.search(nt.greeting_stripped)
        if m:
            slots.shift = f"S{m.group(1)}"
            return
        m = _MESIN_RE.search(nt.greeting_stripped)
        if m:
            slots.notes.append(f"mesin:M{m.group(1)}")

    def _fill_status(self, nt: NormalizedText, slots: NLUSlots) -> None:
        m = _STATUS_RE.search(nt.greeting_stripped)
        if m:
            slots.status = m.group(1).upper().replace(" ", "_")

    def _fill_parameter_type(self, nt: NormalizedText, slots: NLUSlots) -> None:
        if slots.parameter_type:
            return
        text = nt.greeting_stripped
        m = _LATEST_RE.search(text)
        if m:
            slots.parameter_type = "latest"
            slots.notes.append(f"latest:{m.group(1)}")
            return
        m = _MONTH_YYYY_RE.search(text)
        if m:
            slots.parameter_type = "month"
            return
        m = _YEAR_RE.search(text)
        if m:
            slots.parameter_type = "year"
            return

    # ------------------------------------------------------------------
    # Context completion
    # ------------------------------------------------------------------
    def _fill_from_context(self, slots: NLUSlots, context: dict[str, Any]) -> None:
        if not context:
            return
        if slots.date is None and slots.date_preset is None:
            ctx = context.get("date_preset")
            if isinstance(ctx, str) and ctx:
                slots.date_preset = ctx
                slots.parameter_type = ctx
                slots.notes.append("date_from_context")
        if slots.sheet is None:
            ctx = context.get("sheet")
            if isinstance(ctx, str) and ctx.strip():
                slots.sheet = ctx.strip()
                slots.notes.append("sheet_from_context")
        if slots.shift is None:
            ctx = context.get("shift")
            if isinstance(ctx, str) and ctx.strip():
                slots.shift = ctx.strip()
                slots.notes.append("shift_from_context")

    # ------------------------------------------------------------------
    # Missing slot
    # ------------------------------------------------------------------
    @staticmethod
    def _mark_missing(slots: NLUSlots, intent_hint: str | None) -> None:
        """[FIX N-04] Tandai SEMUA slot wajib yang kurang, bukan hanya shift."""
        intent = (slots.intent or intent_hint or "").lower()
        if not intent:
            return
        if intent in {"laporan produksi", "laporan pengiriman", "laporan penjualan"}:
            if slots.date is None and slots.date_preset is None:
                slots.date_preset = "today"
                slots.parameter_type = "today"
                slots.notes.append("default_period:today")
        if intent in {"input pengiriman", "input produksi"} and slots.shift is None:
            slots.missing.append("shift")
        if intent in {"input penjualan", "input pengiriman"} and slots.product is None:
            slots.missing.append("product")
        if (
            intent in {"laporan pengiriman", "laporan produksi", "laporan penjualan"}
            and slots.date is None
            and slots.date_preset is None
        ):
            slots.missing.append("date")


__all__ = ["SlotFiller", "NLUSlots"]