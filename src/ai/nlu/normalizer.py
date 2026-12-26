# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/normalizer.py
"""L1 — Normalizer bahasa Indonesia untuk chat WhatsApp.

Mengubah variasi tulisan user menjadi bentuk kanonik yang bisa dicocokkan
oleh regex/fuzzy/pattern.

Constraint:
    - Pure text transformation. Tidak ada I/O, tidak ada eksekusi.
    - Semua knowledge base ada di src.ai.nlu.lexicon.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from src.ai.nlu.lexicon import (
    ABBREVIATIONS,
    GREETING_PREFIXES,
    NUMBER_WORDS,
    POLITE_PHRASES,
    RELATIVE_DATES,
    SUFFIX_MULTIPLIER,
)


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class NormalizedText:
    raw: str
    normalized: str
    tokens: tuple[str, ...]
    numerals: dict[str, float]
    date_preset: str | None
    date_offsets: tuple[int, ...]
    greeting_stripped: str
    is_greeting_only: bool
    has_polite_marker: bool
    notes: tuple[str, ...] = field(default_factory=tuple)


# ---------------------------------------------------------------------------
# Regex
# ---------------------------------------------------------------------------
_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_ONLY_RE = re.compile(r"[^\w\s]")
_MENTION_RE = re.compile(r"@\d{6,}")
_NUMBER_UNIT_RE = re.compile(
    r"\b(\d+(?:[.,]\d+)?)\s*(rb|ribu|k|jt|juta|mio|m|miliar|b)\b",
    re.IGNORECASE,
)
_RELATIVE_DAYS_RE = re.compile(
    r"\b(\d{1,3})\s+hari\s+(?:yang\s+)?(?:lalu|kemarin|ke\s+belakang)\b",
    re.IGNORECASE,
)
_DATE_NUMERIC_RE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b")
_DATE_TEXT_ID_RE = re.compile(
    r"\b(\d{1,2})\s+"
    r"(januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember|"
    r"jan|feb|mar|apr|jun|jul|agu|ags|sep|okt|nov|des)\b"
    r"(?:\s+(\d{2,4}))?",
    re.IGNORECASE,
)

_ID_MONTHS: dict[str, int] = {
    "januari": 1, "jan": 1, "februari": 2, "feb": 2,
    "maret": 3, "mar": 3, "april": 4, "apr": 4, "mei": 5,
    "juni": 6, "jun": 6, "juli": 7, "jul": 7,
    "agustus": 8, "agu": 8, "ags": 8, "september": 9, "sep": 9,
    "oktober": 10, "okt": 10, "november": 11, "nov": 11,
    "desember": 12, "des": 12,
}


# ---------------------------------------------------------------------------
# Normalizer
# ---------------------------------------------------------------------------
class Normalizer:
    """Facade utama L1. Stateless, thread-safe."""

    def __init__(
        self,
        *,
        abbreviations: dict[str, str] | None = None,
        extra_abbreviations: dict[str, str] | None = None,
    ):
        merged = dict(ABBREVIATIONS)
        if abbreviations:
            merged.update(abbreviations)
        if extra_abbreviations:
            merged.update(extra_abbreviations)
        self._abbrev = merged

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def normalize(self, text: str) -> NormalizedText:
        raw = str(text or "")
        notes: list[str] = []

        # 1. Lowercase + buang mention
        working = _MENTION_RE.sub(" ", raw).lower()

        # 2. Buang emoji noise
        working = self._strip_noise_emoji(working)

        # 3. Ekstrak angka+satuan SEBELUM buang tanda baca
        numbers_pre = self._extract_number_units(working)

        # 4. Buang tanda baca
        working = _PUNCT_ONLY_RE.sub(" ", working)

        # 5. Rapikan spasi
        working = _WHITESPACE_RE.sub(" ", working).strip()

        # 6. Expand singkatan per kata
        tokens_raw = working.split()
        tokens = [self._abbrev.get(tok, tok) for tok in tokens_raw]

        # 7. Deteksi polite markers & sapaan
        has_polite = any(tok in POLITE_PHRASES for tok in tokens)
        tokens_no_polite = [tok for tok in tokens if tok not in POLITE_PHRASES]

        greeting_stripped, is_greeting_only = self._strip_greeting(tokens_no_polite)

        # 8. Rekonstruksi
        normalized = " ".join(tokens_no_polite)
        greeting_text = " ".join(greeting_stripped)

        # 9. Angka informal
        numerals: dict[str, float] = dict(numbers_pre)
        numerals.update(self._extract_number_words(tokens_no_polite))

        # 10. Tanggal
        date_preset = self._detect_date_preset(greeting_text)
        date_offsets = self._detect_relative_days(greeting_text)

        if has_polite:
            notes.append("polite_marker_removed")
        if is_greeting_only:
            notes.append("greeting_only")

        return NormalizedText(
            raw=raw,
            normalized=normalized,
            tokens=tuple(tokens_no_polite),
            numerals=numerals,
            date_preset=date_preset,
            date_offsets=date_offsets,
            greeting_stripped=greeting_text,
            is_greeting_only=is_greeting_only,
            has_polite_marker=has_polite,
            notes=tuple(notes),
        )

    # ------------------------------------------------------------------
    # Emoji stripping
    # ------------------------------------------------------------------
    @staticmethod
    def _strip_noise_emoji(text: str) -> str:
        """Hapus emoji dekoratif; pertahankan ✅❌⚠️ sebagai isyarat."""
        allowed = {"✅", "❌", "⚠", "✓", "✗"}
        out: list[str] = []
        for ch in text:
            code = ord(ch)
            if code < 0x80:
                out.append(ch); continue
            if ch in allowed:
                out.append(ch); continue
            if 0x1F000 <= code <= 0x1FAFF:
                continue
            if 0x2600 <= code <= 0x27BF:
                continue
            out.append(ch)
        return "".join(out)

    # ------------------------------------------------------------------
    # Greeting stripping
    # ------------------------------------------------------------------
    @staticmethod
    def _strip_greeting(tokens: list[str]) -> tuple[list[str], bool]:
        if not tokens:
            return [], False
        joined = " ".join(tokens)
        greeting_multi = ("selamat pagi", "selamat siang", "selamat sore", "selamat malam")
        for prefix in greeting_multi:
            if joined == prefix:
                return [], True
            if joined.startswith(prefix + " "):
                return joined[len(prefix):].strip().split(), False
        if tokens[0] in GREETING_PREFIXES:
            rest = tokens[1:]
            if not rest:
                return [], True
            return rest, False
        return tokens, False

    # ------------------------------------------------------------------
    # Angka
    # ------------------------------------------------------------------
    @staticmethod
    def _extract_number_units(text: str) -> dict[str, float]:
        out: dict[str, float] = {}
        for m in _NUMBER_UNIT_RE.finditer(text):
            num_raw = m.group(1).replace(",", ".")
            try:
                num = float(num_raw)
            except ValueError:
                continue
            multiplier = SUFFIX_MULTIPLIER.get(m.group(2).lower())
            if multiplier is None:
                continue
            out[m.group(0).strip()] = num * multiplier
        return out

    @staticmethod
    def _extract_number_words(tokens: list[str]) -> dict[str, float]:
        out: dict[str, float] = {}
        i = 0
        while i < len(tokens):
            if i + 1 < len(tokens):
                bigram = f"{tokens[i]} {tokens[i + 1]}"
                if bigram in NUMBER_WORDS:
                    out[bigram] = float(NUMBER_WORDS[bigram]); i += 2; continue
                if tokens[i] in NUMBER_WORDS and tokens[i + 1] in SUFFIX_MULTIPLIER:
                    out[bigram] = float(NUMBER_WORDS[tokens[i]]) * SUFFIX_MULTIPLIER[tokens[i + 1]]
                    i += 2; continue
            if tokens[i] in NUMBER_WORDS:
                out[tokens[i]] = float(NUMBER_WORDS[tokens[i]])
            i += 1
        return out

    # ------------------------------------------------------------------
    # Tanggal
    # ------------------------------------------------------------------
    @staticmethod
    def _detect_date_preset(text: str) -> str | None:
        for phrase, preset in RELATIVE_DATES.items():
            if phrase in text:
                return preset
        return None

    @staticmethod
    def _detect_relative_days(text: str) -> tuple[int, ...]:
        out: list[int] = []
        for m in _RELATIVE_DAYS_RE.finditer(text):
            try:
                out.append(-int(m.group(1)))
            except ValueError:
                continue
        return tuple(out)

    # ------------------------------------------------------------------
    # Convenience
    # ------------------------------------------------------------------
    @classmethod
    def parse_date(cls, text: str, today: date | None = None) -> date | None:
        base = today or date.today()
        m = _DATE_NUMERIC_RE.search(text)
        if m:
            try:
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if y < 100:
                    y += 2000
                return date(y, mo, d)
            except ValueError:
                return None
        m = _DATE_TEXT_ID_RE.search(text)
        if m:
            try:
                d = int(m.group(1))
                mo = _ID_MONTHS.get(m.group(2).lower())
                y = int(m.group(3)) if m.group(3) else base.year
                if y < 100:
                    y += 2000
                if mo is None:
                    return None
                return date(y, mo, d)
            except ValueError:
                return None
        return None

    @staticmethod
    def preset_to_range(preset: str, today: date | None = None) -> tuple[date, date] | None:
        base = today or date.today()
        if preset == "today":
            return base, base
        if preset == "yesterday":
            d = base - timedelta(days=1)
            return d, d
        if preset == "this_week":
            return base - timedelta(days=base.weekday()), base
        if preset == "last_week":
            start = base - timedelta(days=base.weekday() + 7)
            return start, start + timedelta(days=6)
        if preset == "this_month":
            return base.replace(day=1), base
        if preset == "last_month":
            last_prev = base.replace(day=1) - timedelta(days=1)
            return last_prev.replace(day=1), last_prev
        if preset == "this_year":
            return base.replace(month=1, day=1), base
        if preset == "last_year":
            y = base.year - 1
            return date(y, 1, 1), date(y, 12, 31)
        return None


__all__ = ["Normalizer", "NormalizedText"]