# /home/nitesane98/Documents/Sistadim-ERP/src/ai/lexicon/promoter.py
"""Promote lexicon PENDING → APPROVED setelah review admin.

[FIX-KB-LEXICON] Migrasi 002_security_tables.sql menghapus
`lexicon_candidate`. Kandidat kini tersimpan sebagai baris
`security.lexicon` dengan `status='PENDING'` + `is_active=FALSE`.

Perubahan kontrak:
  * Parameter `candidate_id` → `lexicon_id` (kolom fisik baru).
  * Return `candidate_id` dipertahankan sebagai alias untuk
    backward-compat pemanggil (tidak ada caller di codebase).

Promote:
  UPDATE security.lexicon
     SET status='APPROVED', is_active=TRUE,
         reviewed_by=:rev, reviewed_at=now()
   WHERE lexicon_id=:lid AND status='PENDING'
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.database.connection import pg_engine

log = logging.getLogger(__name__)


class LexiconPromoter:
    """Promote/reject kandidat lexicon (status PENDING)."""

    def __init__(self, engine: Engine | None = None):
        self._engine = engine or pg_engine

    # ------------------------------------------------------------------
    # Promote
    # ------------------------------------------------------------------
    def promote(self, lexicon_id: int, *, reviewer: str) -> dict[str, Any]:
        reviewer = str(reviewer or "").strip()
        if not reviewer:
            return {"ok": False, "reason": "reviewer wajib diisi."}

        try:
            lid = int(lexicon_id)
        except (TypeError, ValueError):
            return {
                "ok": False,
                "reason": f"lexicon_id tidak valid: {lexicon_id!r}",
            }

        with self._engine.begin() as conn:
            row = conn.execute(text("""
                SELECT phrase, intent
                  FROM security.lexicon
                 WHERE lexicon_id = :lid AND status = 'PENDING'
                 FOR UPDATE
            """), {"lid": lid}).fetchone()

            if row is None:
                return {
                    "ok": False,
                    "reason": f"Kandidat {lid} tidak ada atau bukan PENDING.",
                }

            conn.execute(text("""
                UPDATE security.lexicon
                   SET status      = 'APPROVED',
                       is_active   = TRUE,
                       reviewed_by = :rev,
                       reviewed_at = now(),
                       updated_at  = now()
                 WHERE lexicon_id = :lid
            """), {"lid": lid, "rev": reviewer})

        log.info(
            "Promote lexicon lexicon_id=%s phrase=%r intent=%r by=%s",
            lid, row[0], row[1], reviewer,
        )
        return {
            "ok": True,
            "lexicon_id": lid,
            "candidate_id": lid,  # alias backward-compat
        }

    # ------------------------------------------------------------------
    # Reject
    # ------------------------------------------------------------------
    def reject(
        self,
        lexicon_id: int,
        *,
        reviewer: str,
        note: str = "",
    ) -> dict[str, Any]:
        reviewer = str(reviewer or "").strip()
        if not reviewer:
            return {"ok": False, "reason": "reviewer wajib diisi."}

        try:
            lid = int(lexicon_id)
        except (TypeError, ValueError):
            return {
                "ok": False,
                "reason": f"lexicon_id tidak valid: {lexicon_id!r}",
            }

        with self._engine.begin() as conn:
            res = conn.execute(text("""
                UPDATE security.lexicon
                   SET status      = 'REJECTED',
                       is_active   = FALSE,
                       reviewed_by = :rev,
                       reviewed_at = now(),
                       review_note = :note,
                       updated_at  = now()
                 WHERE lexicon_id = :lid AND status = 'PENDING'
            """), {
                "lid": lid,
                "rev": reviewer,
                "note": str(note or "")[:500],
            })
        ok = (res.rowcount or 0) > 0
        return {
            "ok": ok,
            "lexicon_id": lid,
            "candidate_id": lid,  # alias
            "reason": "" if ok else "Kandidat tidak ditemukan atau bukan PENDING.",
        }

    # ------------------------------------------------------------------
    # Query (read-only)
    # ------------------------------------------------------------------
    def list_pending(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT lexicon_id, phrase, intent, operation, entity,
                       confidence, evidence_count, batch_id, created_at
                  FROM security.lexicon
                 WHERE status = 'PENDING'
                 ORDER BY confidence DESC, created_at DESC
                 LIMIT :lim
            """), {"lim": int(limit)}).fetchall()

        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r._mapping)
            d["candidate_id"] = d["lexicon_id"]  # alias
            out.append(d)
        return out


__all__ = ["LexiconPromoter"]