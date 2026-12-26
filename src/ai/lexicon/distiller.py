# /home/nitesane98/Documents/Sistadim-ERP/src/ai/lexicon/distiller.py
"""Claude-assisted distillation: chat_log (raw) → lexicon (PENDING/APPROVED).

[FIX-KB-LEXICON] Migrasi 002_security_tables.sql menghapus
`lexicon_candidate` dan `lexicon_batch`. Penulisan dialihkan ke:
  * `security.lexicon` dengan `status='PENDING'` + `is_active=FALSE`
    (default; masuk jalur review) ATAU `status='APPROVED'` +
    `is_active=TRUE` (auto-promote, lihat [AUTO-PROMOTE-GATED]).
  * `security.audit_log` (`entity_type='LEXICON_DISTILL'`,
    `action='DISTILL_FINISH'`) sebagai jejak batch — format sama
    dengan backfill migrasi (lihat 002_security_tables.sql).

[AUTO-PROMOTE-GATED] Kandidat di-promote otomatis ke APPROVED HANYA bila
phrase (normalized) muncul sebagai substring dari minimal satu
`message_text` milik salah satu `evidence_ids` yang lolos. Selain itu
tetap PENDING. Tidak menambah ambang baru — memakai _MIN_CONFIDENCE,
_MIN_EVIDENCE, ALLOWED_INTENTS yang sudah ada. Keputusan status
dilakukan di `_persist`; PENDING tetap ada sebagai jalur review
mengikuti design schema (002_security_tables.sql).

Guardrails tidak berubah. Worker batch (CLI / scheduler), bukan
request path.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.ai.claude_client import ClaudeClient, ClaudeError
from src.ai.nlu.lexicon import GREETING_PREFIXES, GREETING_WORDS
from src.ai.response_validator import ALLOWED_INTENTS
from src.database.connection import pg_engine

log = logging.getLogger(__name__)


# ============================================================
# Guardrails (tidak berubah)
# ============================================================
_PII_REGEX = (
    re.compile(r"\binv/[a-z0-9 _.\-]+/\d{1,4}\b", re.IGNORECASE),
    re.compile(r"\b(?:\+?62|0)8\d{7,12}\b"),
    re.compile(r"@(?:c\.us|s\.whatsapp\.net|lid)\b", re.IGNORECASE),
    re.compile(r"\b[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}\b", re.IGNORECASE),
)

_MIN_LEN = 3
_MAX_LEN = 80
_MIN_CONFIDENCE = 0.85
_MIN_EVIDENCE = 3
_MAX_CANDIDATES_PER_BATCH = 30
_MAX_MESSAGES_PER_BATCH = 200
_MAX_TEXT_SAMPLE_CHARS = 200
_MIN_TOKENS_FOR_DISTILL = 2


def _digits_only(text: str) -> str:
    return "".join(c for c in str(text or "") if c.isdigit())


def _looks_like_phone_number(text: str) -> bool:
    n = len(_digits_only(text))
    return 10 <= n <= 15


def _looks_like_pii(text: str) -> bool:
    s = str(text or "")
    for rx in _PII_REGEX:
        if rx.search(s):
            return True
    return _looks_like_phone_number(s)


def _normalize_phrase(phrase: str) -> str:
    return " ".join(str(phrase or "").strip().lower().split())


def _is_valid_phrase(phrase: str) -> bool:
    text = _normalize_phrase(phrase)
    if not (_MIN_LEN <= len(text) <= _MAX_LEN):
        return False
    if _looks_like_pii(text):
        return False
    if not any(c.isalnum() for c in text):
        return False
    return True


def _is_greeting_only(text: str) -> bool:
    tokens = _normalize_phrase(text).split()
    if not tokens:
        return False
    if len(tokens) == 1 and tokens[0] in GREETING_WORDS:
        return True
    if tokens[0] in GREETING_PREFIXES and len(tokens) == 1:
        return True
    joined = " ".join(tokens)
    for prefix in GREETING_PREFIXES:
        if joined == prefix:
            return True
        if joined.startswith(prefix + " "):
            remainder = joined[len(prefix):].strip()
            if not remainder or len(remainder.split()) < 1:
                return True
    return False


# [AUTO-PROMOTE-GATED] Grounding check — clause tunggal yang menentukan
# apakah kandidat boleh langsung aktif (APPROVED) atau harus PENDING.
def _is_phrase_grounded(
    phrase: str,
    evidence_ids: list[str],
    messages_by_id: dict[str, dict[str, Any]],
) -> bool:
    """True bila phrase (normalized) muncul sebagai substring di minimal
    satu `message_text` dari evidence yang lolos pre-filter.

    Alasan: Claude (`_distill`) dapat mem-parafrase. Frasa yang tidak
    harfiah muncul di pesan tidak boleh masuk ke L2 FuzzyMatcher tanpa
    review — lihat docstring modul [AUTO-PROMOTE-GATED].
    """
    phrase_norm = _normalize_phrase(phrase)
    if not phrase_norm:
        return False
    for eid in evidence_ids:
        msg = messages_by_id.get(eid)
        if not msg:
            continue
        text_norm = _normalize_phrase(msg.get("message_text"))
        if phrase_norm in text_norm:
            return True
    return False


# ============================================================
# Distiller
# ============================================================
class LexiconDistiller:
    """Analisis chat_log → usulkan lexicon via Claude."""

    def __init__(
        self,
        engine: Engine | None = None,
        *,
        claude: ClaudeClient | None = None,
        batch_size: int = _MAX_MESSAGES_PER_BATCH,
        min_confidence: float = _MIN_CONFIDENCE,
        min_evidence: int = _MIN_EVIDENCE,
    ):
        self._engine = engine or pg_engine
        self._claude = claude
        self._batch_size = max(int(batch_size), 10)
        self._min_confidence = float(min_confidence)
        self._min_evidence = int(min_evidence)

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------
    def dry_run(self) -> dict[str, Any]:
        messages = self._fetch_pending()
        filtered = self._pre_filter(messages)
        return {
            "fetched": len(messages),
            "after_filter": len(filtered),
            "dropped": len(messages) - len(filtered),
            "sample_kept": [
                {
                    "id": str(m["chat_log_id"]),
                    "text": " ".join(str(m["message_text"]).split())[:80],
                }
                for m in filtered[:5]
            ],
            "sample_dropped": [
                {
                    "id": str(m["chat_log_id"]),
                    "text": " ".join(str(m["message_text"]).split())[:80],
                }
                for m in messages
                if m not in filtered
            ][:5],
        }

    def run_once(self) -> dict[str, Any]:
        batch_id = (
            f"LEX-{datetime.now(timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:8]}"
        )
        started = datetime.now(timezone.utc)
        self._start_batch(batch_id)

        try:
            messages = self._fetch_pending()
            if not messages:
                self._finish_batch(
                    batch_id, scanned=0, created=0, skipped=0,
                )
                return {
                    "batch_id": batch_id,
                    "fetched": 0,
                    "after_filter": 0,
                    "created": 0,
                    "skipped": 0,
                    "auto_promoted": 0,
                    "claude_called": False,
                }

            filtered = self._pre_filter(messages)
            if not filtered:
                self._mark_processed(messages, batch_id)
                self._finish_batch(
                    batch_id,
                    scanned=len(messages),
                    created=0,
                    skipped=len(messages),
                    claude_called=False,
                )
                return {
                    "batch_id": batch_id,
                    "fetched": len(messages),
                    "after_filter": 0,
                    "created": 0,
                    "skipped": len(messages),
                    "auto_promoted": 0,
                    "claude_called": False,
                    "note": (
                        "Semua pesan tersaring pre-filter (greeting/duplikat)."
                    ),
                }

            proposals, claude_called = self._distill(filtered)
            created, skipped, auto_promoted = self._persist(
                proposals, filtered, batch_id,
            )
            self._mark_processed(messages, batch_id)
            self._finish_batch(
                batch_id,
                scanned=len(messages),
                created=created,
                skipped=skipped,
                claude_called=claude_called,
            )
            duration_ms = int(
                (datetime.now(timezone.utc) - started).total_seconds() * 1000
            )
            return {
                "batch_id": batch_id,
                "fetched": len(messages),
                "after_filter": len(filtered),
                "created": created,
                "skipped": skipped,
                "auto_promoted": auto_promoted,
                "claude_called": claude_called,
                "duration_ms": duration_ms,
            }
        except Exception as exc:
            log.exception("Distiller run_once gagal batch_id=%s", batch_id)
            self._finish_batch(batch_id, error=str(exc)[:500])
            raise

    # ------------------------------------------------------------------
    # DB — chat_log input
    # ------------------------------------------------------------------
    def _fetch_pending(self) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT chat_log_id, message_text, "timestamp"
                  FROM security.chat_log
                 WHERE direction = 'IN'
                   AND lexicon_processed_at IS NULL
                   AND message_text IS NOT NULL
                   AND length(btrim(message_text)) >= :minlen
                 ORDER BY "timestamp"
                 LIMIT :lim
            """), {
                "lim": self._batch_size,
                "minlen": _MIN_LEN,
            }).fetchall()
        return [dict(r._mapping) for r in rows]

    def _pre_filter(
        self,
        messages: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        known_phrases = self._load_known_phrases()
        out: list[dict[str, Any]] = []
        for m in messages:
            text_ = _normalize_phrase(m.get("message_text"))
            if _is_greeting_only(text_):
                continue
            if len(text_.split()) < _MIN_TOKENS_FOR_DISTILL:
                continue
            if text_ in known_phrases:
                continue
            out.append(m)
        return out

    def _load_known_phrases(self) -> set[str]:
        """Phrase yang sudah APPROVED (= is_active=TRUE di lexicon)."""
        known: set[str] = set()
        try:
            with self._engine.connect() as conn:
                rows = conn.execute(text("""
                    SELECT phrase FROM security.lexicon WHERE is_active = TRUE
                """)).fetchall()
            known.update(_normalize_phrase(r[0]) for r in rows if r[0])
        except Exception:
            pass
        return known

    # ------------------------------------------------------------------
    # Claude
    # ------------------------------------------------------------------
    def _distill(
        self,
        messages: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], bool]:
        if self._claude is None:
            try:
                self._claude = ClaudeClient()
            except ClaudeError as exc:
                log.warning(
                    "Claude tidak tersedia; distillation dilewati: %s", exc,
                )
                return [], False

        sample = [
            {
                "id": str(m["chat_log_id"]),
                "text": " ".join(str(m["message_text"]).split())[
                    :_MAX_TEXT_SAMPLE_CHARS
                ],
            }
            for m in messages
        ]

        allowed_intents = sorted(ALLOWED_INTENTS.keys())
        prompt = (
            "Anda menganalisis pesan WhatsApp karyawan ke chatbot ERP.\n"
            "Tugas: identifikasi frasa (phrase) yang BELUM terdaftar dan "
            "petakan ke intent yang SAH.\n\n"
            "Intent yang DIIZINKAN (pilih salah satu, jangan mengarang):\n"
            + "\n".join(f"- {i}" for i in allowed_intents)
            + "\n\nAturan:\n"
            "- phrase harus LITERAL dari pesan (lowercase, tanpa normalisasi).\n"
            "- JANGAN sertakan PII (nomor telepon, email, nomor invoice).\n"
            "- confidence: 0.0-1.0.\n"
            "- evidence_ids: minimal 3 chat_log_id yang mendukung.\n"
            "- Kembalikan HANYA JSON object dengan field 'candidates'.\n\n"
            "Format:\n"
            "{\n"
            '  "candidates": [\n'
            "    {\n"
            '      "phrase": "cek stok kristal hari ini",\n'
            '      "intent": "laporan_produksi",\n'
            '      "operation": "READ",\n'
            '      "entity": "produksi",\n'
            '      "action": "laporan",\n'
            '      "confidence": 0.92,\n'
            '      "reason": "frasa laporan stok",\n'
            '      "evidence_ids": ["abc","def","ghi"]\n'
            "    }\n"
            "  ]\n"
            "}\n\n"
            f"PESAN:\n{json.dumps(sample, ensure_ascii=False)}"
        )

        try:
            raw = self._claude.generate_json(prompt)
        except ClaudeError as exc:
            log.warning("Claude distillation gagal: %s", exc)
            return [], True

        if not isinstance(raw, dict):
            return [], True
        candidates = raw.get("candidates") or []
        if not isinstance(candidates, list):
            return [], True
        return [c for c in candidates if isinstance(c, dict)], True

    # ------------------------------------------------------------------
    # Persist — [FIX-KB-LEXICON] ke security.lexicon
    #             [AUTO-PROMOTE-GATED] status ditentukan grounding.
    # ------------------------------------------------------------------
    def _persist(
        self,
        proposals: list[dict[str, Any]],
        messages: list[dict[str, Any]],
        batch_id: str,
    ) -> tuple[int, int, int]:
        """Persist proposals.

        Return (created, skipped, auto_promoted):
          * auto_promoted = baris yang lolos grounding + semua guardrail
            → langsung status='APPROVED', is_active=TRUE.
          * sisa yang lolos guardrail namun TIDAK grounded →
            status='PENDING', is_active=FALSE (jalur review).

        [AUTO-PROMOTE-GATED] Tidak menambah ambang baru; memakai
        _MIN_CONFIDENCE, _MIN_EVIDENCE, dan ALLOWED_INTENTS yang sudah
        ada. Grounding diuji di `_is_phrase_grounded`.
        """
        if not proposals:
            return 0, 0, 0

        valid_ids = {str(m["chat_log_id"]) for m in messages}
        messages_by_id = {str(m["chat_log_id"]): m for m in messages}

        created = 0
        skipped = 0
        auto_promoted = 0

        with self._engine.begin() as conn:
            for prop in proposals[:_MAX_CANDIDATES_PER_BATCH]:
                phrase = _normalize_phrase(prop.get("phrase"))
                intent = str(prop.get("intent") or "").strip().lower()

                if not _is_valid_phrase(phrase):
                    skipped += 1
                    continue
                if intent not in ALLOWED_INTENTS:
                    skipped += 1
                    continue

                try:
                    confidence = float(prop.get("confidence") or 0.0)
                except (TypeError, ValueError):
                    confidence = 0.0
                if confidence < self._min_confidence:
                    skipped += 1
                    continue

                evidence_ids = [
                    str(x) for x in (prop.get("evidence_ids") or [])
                    if str(x) in valid_ids
                ]
                if len(evidence_ids) < self._min_evidence:
                    skipped += 1
                    continue

                # [AUTO-PROMOTE-GATED]
                grounded = _is_phrase_grounded(
                    phrase, evidence_ids, messages_by_id,
                )
                if grounded:
                    status = "APPROVED"
                    is_active = True
                else:
                    status = "PENDING"
                    is_active = False

                row = conn.execute(text("""
                    INSERT INTO security.lexicon
                        (phrase, intent, operation, entity, action,
                         confidence, source, is_active, priority, language,
                         status, claude_reason, evidence_count,
                         evidence_ids, batch_id, created_at)
                    VALUES
                        (:phrase, :intent, :op, :entity, :action,
                         :conf, 'DISTILLED', :active, 100, 'id',
                         :status, :reason, :ev_count,
                         CAST(:ev_ids AS JSONB), :batch, now())
                    ON CONFLICT (phrase, intent, language) DO NOTHING
                    RETURNING lexicon_id
                """), {
                    "phrase":   phrase,
                    "intent":   intent,
                    "op":       (
                        str(prop.get("operation") or "").strip().upper()
                        or None
                    ),
                    "entity":   (
                        str(prop.get("entity") or "").strip() or None
                    ),
                    "action":   (
                        str(prop.get("action") or "").strip() or None
                    ),
                    "conf":     confidence,
                    "reason":   (
                        str(prop.get("reason") or "")[:500] or None
                    ),
                    "ev_count": len(evidence_ids),
                    "ev_ids":   json.dumps(evidence_ids),
                    "batch":    batch_id,
                    "active":   is_active,
                    "status":   status,
                }).fetchone()

                if row is not None:
                    created += 1
                    if grounded:
                        auto_promoted += 1

        return created, skipped, auto_promoted

    def _mark_processed(
        self,
        messages: list[dict[str, Any]],
        batch_id: str,
    ) -> None:
        if not messages:
            return
        ids = [str(m["chat_log_id"]) for m in messages]
        with self._engine.begin() as conn:
            conn.execute(text("""
                UPDATE security.chat_log
                   SET lexicon_processed_at = now(),
                       lexicon_batch_id     = :bid
                 WHERE chat_log_id = ANY(:ids)
            """), {"ids": ids, "bid": batch_id})

    # ------------------------------------------------------------------
    # Batch tracking — [FIX-KB-LEXICON] lewat audit_log
    # ------------------------------------------------------------------
    def _start_batch(self, batch_id: str) -> None:
        """[FIX-KB-LEXICON] No-op.

        Migrasi 002_security_tables.sql hanya mem-backfill baris
        `DISTILL_FINISH` ke audit_log (tidak ada START). Dipertahankan
        sebagai method agar kontrak `run_once()` tidak berubah.
        """
        del batch_id  # intentionally no-op

    def _finish_batch(
        self,
        batch_id: str,
        *,
        scanned: int = 0,
        created: int = 0,
        skipped: int = 0,
        claude_called: bool = False,
        error: str | None = None,
    ) -> None:
        """[FIX-KB-LEXICON] Catat hasil run ke security.audit_log.

        Format mengikuti backfill migrasi (002_security_tables.sql):
        audit_id='AUD-LEXB-<batch>', entity_type='LEXICON_DISTILL',
        action='DISTILL_FINISH', after_data=JSONB stats.
        """
        stats = {
            "chat_log_scanned": scanned,
            "candidate_created": created,
            "candidate_skipped": skipped,
            "claude_calls": 1 if claude_called else 0,
            "last_error": error,
        }
        audit_id = (f"AUD-LEXB-{batch_id}")[:50]
        try:
            with self._engine.begin() as conn:
                conn.execute(text("""
                    INSERT INTO security.audit_log
                        (audit_id, "timestamp", request_id, user_id,
                         entity_type, entity_id, action,
                         before_data, after_data, reason,
                         ip_address, user_agent)
                    VALUES
                        (:aid, now(), :rid, 'system',
                         'LEXICON_DISTILL', :bid, 'DISTILL_FINISH',
                         '', :stats, 'Lexicon distillation run',
                         '', '')
                    ON CONFLICT (audit_id) DO NOTHING
                """), {
                    "aid":   audit_id,
                    "rid":   batch_id,
                    "bid":   batch_id,
                    "stats": json.dumps(
                        stats, ensure_ascii=False, default=str,
                    ),
                })
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "Gagal mencatat audit distillation batch_id=%s: %s",
                batch_id, exc,
            )


# ============================================================
# CLI (tidak berubah)
# ============================================================
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Distill chat_log → security.lexicon (PENDING/APPROVED)."
    )
    p.add_argument("--dry", action="store_true",
                   help="Fetch + filter, tanpa panggil Claude.")
    p.add_argument("--batch-size", type=int, default=_MAX_MESSAGES_PER_BATCH)
    p.add_argument("--min-confidence", type=float, default=_MIN_CONFIDENCE)
    p.add_argument("--min-evidence", type=int, default=_MIN_EVIDENCE)
    return p


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = _build_parser().parse_args(
        argv if argv is not None else sys.argv[1:]
    )
    d = LexiconDistiller(
        batch_size=args.batch_size,
        min_confidence=args.min_confidence,
        min_evidence=args.min_evidence,
    )
    if args.dry:
        result = d.dry_run()
    else:
        result = d.run_once()
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["LexiconDistiller"]