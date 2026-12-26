"""Tambahkan 1 sinonim baru ke DB saat runtime (tanpa deploy).

Penggunaan:
    python -m scripts.db.add_synonym faktur_agen faktur_agen invoice_jatuh_tempo
    python -m scripts.db.add_synonym --phrase "nota tagihan" --intent invoice_jatuh_tempo

Atau via Python interaktif:
    from scripts.db.add_synonym import add_synonym
    add_synonym("bill", "invoice_jatuh_tempo")

Idempotent: ON CONFLICT DO UPDATE.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_THIS = Path(__file__).resolve()
_ROOT = _THIS.parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("add_synonym")


_INSERT_SQL = text("""
    INSERT INTO security.intent_synonym
        (phrase, canonical_intent, priority, is_active)
    VALUES (:phrase, :intent, :prio, TRUE)
    ON CONFLICT (phrase, canonical_intent) DO UPDATE
        SET is_active  = TRUE,
            updated_at = now()
    RETURNING synonym_id
""")


def add_synonym(
    phrase: str,
    intent_key: str,
    *,
    priority: int = 100,
) -> int:
    """Tambahkan sinonim. Return synonym_id. Idempotent."""
    phrase_clean = " ".join(str(phrase or "").strip().lower().split())
    if not phrase_clean or not intent_key:
        raise ValueError("phrase dan intent_key wajib diisi.")
    with pg_engine.begin() as conn:
        row = conn.execute(_INSERT_SQL, {
            "phrase": phrase_clean,
            "intent": str(intent_key).strip(),
            "prio":   int(priority),
        }).fetchone()
    return int(row[0]) if row else 0


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--phrase", required=True)
    p.add_argument("--intent", required=True)
    p.add_argument("--priority", type=int, default=100)
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    sid = add_synonym(args.phrase, args.intent, priority=args.priority)
    log.info(
        "OK synonym_id=%d. Reload cache: SynonymRegistry().reload()",
        sid,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())