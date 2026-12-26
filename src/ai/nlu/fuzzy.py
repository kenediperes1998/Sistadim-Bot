# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/fuzzy.py
"""L2 — Fuzzy matching untuk NLU SISTADIM.

Mencocokkan token user ke kata kunci yang dikenal (typo-tolerant) dengan
Levenshtein distance tanpa dependensi eksternal.

Perbaikan audit:
  - [FIX N-07] ``threshold``/``max_distance`` di ``__init__`` BENAR-BENAR
    dipakai sebagai override global; jika tidak diberikan, toleransi
    adaptif per panjang token tetap berlaku.
  - [FIX N-10] Threshold dinaikkan menjadi minimal 0.85 ketika token user
    adalah PREFIX dari keyword (mis. ``produk`` prefix ``produksi``).
    Sebelumnya ``produk`` (6 char) dianggap cocok dengan ``produksi``
    (8 char, levenshtein 2, similarity 0.75) sehingga pertanyaan
    "daftar produk" salah diklasifikasikan sebagai "laporan produksi".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from src.ai.nlu.lexicon import INTENT_KEYWORDS


@dataclass(frozen=True)
class FuzzyMatch:
    intent: str
    user_token: str
    matched_keyword: str
    distance: int
    score: float


def levenshtein(a: str, b: str, *, max_distance: int = 4) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if abs(len(a) - len(b)) > max_distance:
        return max_distance + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        row_min = cur[0]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if cur[j] < row_min:
                row_min = cur[j]
        if row_min > max_distance:
            return max_distance + 1
        prev = cur
    return prev[-1]


def similarity(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    m = max(len(a), len(b))
    if not m:
        return 0.0
    return 1.0 - (levenshtein(a, b) / m)


def _adaptive_tolerance(token: str) -> tuple[float, int]:
    n = len(token)
    if n < 4:
        return 0.85, 1
    if n <= 7:
        return 0.72, 2
    return 0.70, 3


class FuzzyMatcher:
    def __init__(
        self,
        keyword_map: dict[str, Iterable[str]] | None = None,
        *,
        threshold: float | None = None,
        max_distance: int | None = None,
    ):
        self._map = {
            intent: tuple(kws)
            for intent, kws in (keyword_map or INTENT_KEYWORDS).items()
        }
        self._threshold_override = (
            float(threshold) if threshold is not None else None
        )
        self._max_distance_override = (
            int(max_distance) if max_distance is not None else None
        )
        index: dict[str, list[str]] = {}
        for intent, keywords in self._map.items():
            for kw in keywords:
                for token in kw.split():
                    index.setdefault(token, []).append(intent)
        self._index = index

    # ------------------------------------------------------------------
    # Toleransi per-(token, keyword)
    # ------------------------------------------------------------------
    def _tolerance_for(self, token: str, keyword: str) -> tuple[float, int]:
        # Override eksplisit diutamakan.
        if (
            self._threshold_override is not None
            and self._max_distance_override is not None
        ):
            return self._threshold_override, self._max_distance_override

        threshold, max_d = _adaptive_tolerance(token)
        # [FIX N-10] Prefix-only (user lebih pendek dari keyword, dan
        # keyword berawalan token) rawan false positive karena suffix
        # generik (mis. "si"). Naikkan threshold minimum.
        if keyword.startswith(token) and keyword != token:
            threshold = max(threshold, 0.85)
        return threshold, max_d

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def match_token(self, token: str) -> tuple[str, str, float] | None:
        token = str(token or "").strip().lower()
        if not token:
            return None
        if token in self._index:
            return self._index[token][0], token, 1.0

        best: tuple[str, str, float] | None = None
        for kw, intents in self._index.items():
            threshold, max_d = self._tolerance_for(token, kw)
            if abs(len(kw) - len(token)) > max_d:
                continue
            d = levenshtein(token, kw, max_distance=max_d)
            if d > max_d:
                continue
            score = 1.0 - (d / max(len(kw), len(token)))
            if score < threshold:
                continue
            if best is None or score > best[2]:
                best = (intents[0], kw, score)
        return best

    def match_tokens(self, tokens: Iterable[str]) -> dict[str, FuzzyMatch]:
        out: dict[str, FuzzyMatch] = {}
        for tok in tokens:
            hit = self.match_token(tok)
            if hit is None:
                continue
            intent, matched_kw, score = hit
            current = out.get(intent)
            if current is None or score > current.score:
                _, tok_max_d = self._tolerance_for(tok, matched_kw)
                out[intent] = FuzzyMatch(
                    intent=intent,
                    user_token=tok,
                    matched_keyword=matched_kw,
                    distance=levenshtein(
                        tok, matched_kw, max_distance=tok_max_d,
                    ),
                    score=score,
                )
        return out

    def best_intent(self, tokens: Iterable[str]) -> tuple[str, float] | None:
        hits = self.match_tokens(tokens)
        if not hits:
            return None
        best = max(hits.items(), key=lambda kv: kv[1].score)
        return best[0], best[1].score


__all__ = ["FuzzyMatcher", "FuzzyMatch", "levenshtein", "similarity"]