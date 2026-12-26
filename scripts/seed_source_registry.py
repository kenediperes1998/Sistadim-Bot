# /home/nitesane98/Documents/Sistadim-ERP/scripts/db/seed_source_registry.py
"""Seed `security.source_registry` dari konstanta SOURCE_REGISTRY.

Sumber tunggal: `src/config/database_schema.py::SOURCE_REGISTRY`.

Penggunaan (dari root project):
    python -m scripts.db.seed_source_registry

Idempotent: baris existing akan di-UPDATE agar DB selalu sinkron dengan
konstanta runtime. Baris baru akan di-INSERT.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Bootstrap: pastikan project root ada di sys.path SEBELUM import `src.*`.
# ---------------------------------------------------------------------------
_THIS_FILE = Path(__file__).resolve()
_PROJECT_ROOT = _THIS_FILE.parents[2]   # scripts/db/seed_source_registry.py → root
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from sqlalchemy import text  # noqa: E402

from src.config.database_schema import SOURCE_REGISTRY  # noqa: E402
from src.database.connection import pg_engine  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("seed_source_registry")


_INSERT_SQL = text("""
    INSERT INTO security.source_registry
        (source_code, domain, logical_name, physical_source,
         adapter, write_policy, notes, status)
    VALUES
        (:source_code, :domain, :logical_name, :physical_source,
         :adapter, :write_policy, :notes, :status)
    ON CONFLICT (source_code) DO UPDATE SET
        domain          = EXCLUDED.domain,
        logical_name    = EXCLUDED.logical_name,
        physical_source = EXCLUDED.physical_source,
        adapter         = EXCLUDED.adapter,
        write_policy    = EXCLUDED.write_policy,
        notes           = EXCLUDED.notes,
        status          = EXCLUDED.status
""")


def main() -> int:
    if not SOURCE_REGISTRY:
        log.error("SOURCE_REGISTRY kosong — tidak ada yang di-seed.")
        return 1

    written = 0
    with pg_engine.begin() as conn:
        for row in SOURCE_REGISTRY:
            conn.execute(_INSERT_SQL, {
                "source_code":     row.get("source_code", ""),
                "domain":          row.get("domain", ""),
                "logical_name":    row.get("logical_name", ""),
                "physical_source": row.get("physical_source", ""),
                "adapter":         row.get("adapter", ""),
                "write_policy":    row.get("write_policy", ""),
                "notes":           row.get("notes", ""),
                "status":          row.get("status", "AKTIF"),
            })
            written += 1

    log.info(
        "source_registry seeded: %d entri dari SOURCE_REGISTRY.", written
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())