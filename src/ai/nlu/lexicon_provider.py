# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/lexicon_provider.py
"""Merge static lexicon + DB lexicon (runtime).

Kontrak:
    - Method `keywords()` mengembalikan dict[str, tuple[str, ...]]
      dengan bentuk IDENTIK dengan `lexicon.INTENT_KEYWORDS`.
    - Fallback WAJIB ke static lexicon bila DB tidak tersedia —
      chatbot tetap berjalan meski Postgres/Redis down.
    - Cache L1 in-memory TTL (default 300s) — single-node aman.

Modul ini TIDAK mengubah `lexicon.py` (tetap sebagai bootstrap).
Konsumen (mis. `api/routes/nlu_hybrid.py`) opt-in dengan:
    provider = LexiconProvider(engine=pg_engine)
    fuzzy = FuzzyMatcher(keyword_map=provider.keywords())
    pipeline = NLUPipeline(fuzzy=fuzzy)
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.ai.nlu import lexicon as _static
from src.database.connection import pg_engine

log = logging.getLogger(__name__)


_DEFAULT_TTL_SECONDS = 300


class LexiconProvider:
    """Thread-safe, TTL-based lexicon provider (static ⊕ DB)."""

    def __init__(
        self,
        *,
        engine: Engine | None = None,
        ttl_seconds: int = _DEFAULT_TTL_SECONDS,
        language: str = "id",
    ):
        self._engine = engine or pg_engine
        self._ttl = max(int(ttl_seconds), 0)
        self._language = str(language or "id").strip() or "id"
        self._lock = threading.RLock()
        self._cache: dict[str, tuple[str, ...]] | None = None
        self._cache_at: float = 0.0
        self._last_error: str | None = None

    # ------------------------------------------------------------------
    # Public API — kompatibel dengan lexicon.INTENT_KEYWORDS
    # ------------------------------------------------------------------
    def keywords(self) -> dict[str, tuple[str, ...]]:
        with self._lock:
            if self._is_fresh():
                return dict(self._cache or {})
            self._cache = self._load()
            self._cache_at = time.monotonic()
            return dict(self._cache)

    def refresh(self) -> None:
        with self._lock:
            self._cache = None
            self._cache_at = 0.0

    @property
    def last_error(self) -> str | None:
        return self._last_error

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _is_fresh(self) -> bool:
        if self._cache is None:
            return False
        if self._ttl <= 0:
            return True
        return (time.monotonic() - self._cache_at) < self._ttl

    def _load(self) -> dict[str, tuple[str, ...]]:
        # Bootstrap dari static (jaminan fallback)
        merged: dict[str, set[str]] = {
            str(intent): set(kws or ())
            for intent, kws in _static.INTENT_KEYWORDS.items()
        }

        # Tambah dari DB
        try:
            rows = self._read_db()
            self._last_error = None
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)[:300]
            log.warning(
                "LexiconProvider: baca DB gagal; fallback ke static: %s", exc,
            )
            rows = []

        for row in rows:
            intent = str(row.get("intent") or "").strip().lower()
            phrase = str(row.get("phrase") or "").strip().lower()
            if not intent or not phrase:
                continue
            merged.setdefault(intent, set()).add(phrase)

        return {k: tuple(sorted(v)) for k, v in merged.items()}

    def _read_db(self) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT intent, phrase
                  FROM security.lexicon
                 WHERE is_active = TRUE
                   AND language = :lang
                 ORDER BY priority DESC, phrase
            """), {"lang": self._language}).fetchall()
        return [dict(r._mapping) for r in rows]


__all__ = ["LexiconProvider"]