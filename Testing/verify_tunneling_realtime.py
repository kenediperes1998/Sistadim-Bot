# scripts/verify_tunneling_realtime.py
"""
Ukur lag efektif TunnelingService.

Pemakaian:
    python -m scripts.verify_tunneling_realtime --wait 120
"""
from __future__ import annotations
import argparse
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine
from src.services.tunneling_service import TunnelingService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("verify_tunneling_realtime")


def _sheet_state_snapshot() -> dict:
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT sheet_name, last_pull_at, revision_token
              FROM sync.sheet_state
             WHERE source = 'B'
        """)).fetchall()
    return {
        str(r.sheet_name): {
            "last_pull_at": r.last_pull_at,
            "revision_token": r.revision_token,
        }
        for r in rows
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--wait", type=int, default=120,
                   help="Detik observasi (default 120).")
    args = p.parse_args(argv)

    before = _sheet_state_snapshot()
    log.info("Snapshot awal: %d sheets di sync.sheet_state", len(before))

    service = TunnelingService()
    if not service.start():
        log.error("TunnelingService tidak aktif — cek env.")
        return 1
    log.info("Service started; observasi %ds...", args.wait)

    start = time.monotonic()
    try:
        time.sleep(args.wait)
    finally:
        service.stop()

    after = _sheet_state_snapshot()
    elapsed = time.monotonic() - start
    pulls = []
    for name, meta in after.items():
        prev = before.get(name)
        if prev is None or prev.get("last_pull_at") != meta.get("last_pull_at"):
            pulls.append((name, meta.get("last_pull_at")))

    log.info("Selama %.1fs, %d sheet di-pull:", elapsed, len(pulls))
    for name, ts in pulls[:20]:
        log.info("  %-32s last_pull_at=%s", name, ts)

    status = service.status()
    log.info("last_result=%s", status.get("last_result"))
    if not pulls:
        log.warning(
            "Tidak ada pull dalam %.0fs — kemungkinan semua revisi sama, "
            "atau kuota/rate limit memblokir. Cek log aplikasi.",
            elapsed,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())