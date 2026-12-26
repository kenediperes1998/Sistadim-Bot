"""Diagnostik read-only: tampilkan semua pattern `nama_customer`
di `security.filter_grammar` (semua priority, semua is_active).

Berguna untuk memastikan post-processor `find_filters` menangani
state DB yang bersih maupun yang memuat duplikat lama.

Jalankan:
    python -m scripts.diagnose_filter_grammar_nama_customer
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def main() -> int:
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT grammar_id, priority, is_active, pattern
              FROM security.filter_grammar
             WHERE filter_key = 'nama_customer'
             ORDER BY priority ASC, grammar_id ASC
        """)).fetchall()

    print(f"[diag] rows for filter_key='nama_customer': {len(rows)}")
    for r in rows:
        print(
            f"  gid={r.grammar_id} prio={r.priority} "
            f"active={r.is_active}"
        )
        print(f"    {r.pattern}")

    # Probe: apa yang dikembalikan find_filters untuk dua input kunci?
    from src.services import query_filter as qf
    probes = [
        "outstanding invoice agen menceng",
        "outstanding invoice agen menceng 3",
        "laporan invoice agen kamal hari ini",
        "laporan invoice agen pak ovral",
    ]
    print()
    print("[diag] find_filters probes:")
    for t in probes:
        print(f"  {t!r} → {qf.find_filters(t)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())