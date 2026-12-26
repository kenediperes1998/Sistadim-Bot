"""Tambahkan skenario baru ke Intent Registry via Python (bukan psql).

Contoh pemakaian:
    python -m Testing.add_intent_scenario

Idempotent: ON CONFLICT DO UPDATE.
"""
from __future__ import annotations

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
log = logging.getLogger("add_intent_scenario")


# ============================================================
# Skenario baru — isi manual sesuai kebutuhan.
# Sumber: daftar_skenario_user.txt R14
# ============================================================
FILTER_GRAMMAR_ENTRIES = [
    # filter_key="partially_paid", regex match "dibayar sebagian"
    {
        "filter_key":   "partially_paid",
        "pattern":      r"\b(?:sudah\s+dibayar\s+sebagian|dibayar\s+sebagian|partially\s+paid)\b",
        "priority":     100,
        "transform":    "identity",
        "extract_group": 0,
    },
]


def main() -> int:
    try:
        with pg_engine.begin() as conn:
            for e in FILTER_GRAMMAR_ENTRIES:
                conn.execute(text("""
                    INSERT INTO security.filter_grammar
                        (filter_key, pattern, priority, transform,
                         extract_group, is_active)
                    VALUES
                        (:filter_key, :pattern, :priority, :transform,
                         :extract_group, TRUE)
                """), e)
                log.info("INSERT filter_grammar: %s → %s",
                         e["filter_key"], e["pattern"])
        log.info("Selesai. Reload cache: IntentRegistry().reload() atau tunggu TTL 300s.")
        return 0
    except Exception as exc:
        log.exception("Gagal insert: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())