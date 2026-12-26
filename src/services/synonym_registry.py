"""DB-driven synonym registry.

Memetakan phrase user → intent_key kanonik. Melengkapi `IntentRegistry`
(intent + dispatch) dengan lapisan sinonim.

Tujuan:
    Memindahkan hardcode sinonim (faktur → invoice, nota → invoice,
    bill → invoice, dll.) dari `_INTENT_SYNONYM_MAP` di
    `src.ai.nlu.pipeline` ke DB. Penambahan sinonim baru cukup INSERT
    ke `security.intent_synonym` + `reload()` — tanpa deploy.

Tabel: security.intent_synonym
    phrase (TEXT, case-insensitive), canonical_intent (intent_key),
    priority (ASC = didahulukan), is_active.

Fallback: jika DB unreachable → registry kosong (pipeline tetap pakai
`_INTENT_SYNONYM_MAP` static). Fail-open: TIDAK pernah raise.

Kontrak:
    get_registry().resolve_intent(phrase) → intent_key | None
    get_registry().health() → dict
    get_registry().reload() → None
"""
from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

_DEFAULT_TTL_SECONDS = int(os.getenv("SYNONYM_REGISTRY_TTL_SECONDS", "300"))


@dataclass
class _State:
    loaded_at: float = 0.0
    synonyms: dict[str, str] = field(default_factory=dict)
    db_ok: bool = False
    last_error: str | None = None


class SynonymRegistry:
    def __init__(self, ttl_seconds: int | None = None):
        self._ttl = (
            _DEFAULT_TTL_SECONDS
            if ttl_seconds is None
            else max(int(ttl_seconds), 0)
        )
        self._lock = threading.RLock()
        self._state = _State()

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------
    def health(self) -> dict[str, Any]:
        self._ensure_loaded()
        with self._lock:
            return {
                "ttl_seconds": self._ttl,
                "loaded_at": self._state.loaded_at,
                "db_ok": self._state.db_ok,
                "last_error": self._state.last_error,
                "counts": {"synonyms": len(self._state.synonyms)},
            }

    def resolve_intent(self, phrase: str) -> str | None:
        """Return intent_key untuk `phrase` (case-insensitive), atau None."""
        self._ensure_loaded()
        key = " ".join(str(phrase or "").strip().lower().split())
        if not key:
            return None
        with self._lock:
            return self._state.synonyms.get(key)

    def invalidate(self) -> None:
        with self._lock:
            self._state = _State()

    def reload(self) -> None:
        with self._lock:
            self._state = _State()
            self._ensure_loaded()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _ensure_loaded(self) -> None:
        with self._lock:
            age = time.monotonic() - self._state.loaded_at
            if self._state.loaded_at > 0 and age < self._ttl:
                return
            self._load()

    def _load(self) -> None:
        data = self._read_db()
        state = _State(
            loaded_at=time.monotonic(),
            db_ok=bool(data.get("_db_ok", False)),
            last_error=data.get("_error"),
        )
        for phrase, intent_key in data.get("synonyms", []):
            state.synonyms[phrase] = intent_key
        self._state = state
        logger.info(
            "SynonymRegistry loaded: synonyms=%d db_ok=%s",
            len(state.synonyms), state.db_ok,
        )

    def _read_db(self) -> dict[str, Any]:
        try:
            from sqlalchemy import text
            from src.database.connection import pg_engine
        except Exception as exc:  # noqa: BLE001
            return {"_db_ok": False, "_error": f"import: {exc}", "synonyms": []}

        try:
            with pg_engine.connect() as conn:
                rows = conn.execute(text("""
                    SELECT LOWER(TRIM(phrase)), canonical_intent
                      FROM security.intent_synonym
                     WHERE is_active = TRUE
                     ORDER BY priority ASC
                """)).fetchall()
        except Exception as exc:  # noqa: BLE001
            logger.warning("SynonymRegistry: read DB gagal: %s", exc)
            return {
                "_db_ok": False,
                "_error": str(exc)[:300],
                "synonyms": [],
            }

        return {
            "_db_ok": True,
            "_error": None,
            "synonyms": [(str(r[0]), str(r[1])) for r in rows],
        }


_singleton: SynonymRegistry | None = None
_lock = threading.Lock()


def get_registry() -> SynonymRegistry:
    global _singleton
    if _singleton is None:
        with _lock:
            if _singleton is None:
                _singleton = SynonymRegistry()
    return _singleton


def reset_registry() -> None:
    global _singleton
    with _lock:
        _singleton = None


__all__ = ["SynonymRegistry", "get_registry", "reset_registry"]