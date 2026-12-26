# scripts/db/audit_derive_state.py
"""Audit state derivasi: staging_master, termin, agen, batch, derivasi_state.

Dump JSON lengkap ke stdout, atau ringkasan tabel bila tanpa --dump.

Penggunaan:
    python -m Testing.audit_derive_state            # ringkasan
    python -m Testing.audit_derive_state --dump     # full JSON
    python -m Testing.audit_derive_state --detect-mismatch
        → exit code 1 bila ada agen yang agen_term != batch_term
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def _fetch(conn, sql, params=None):
    return [dict(r._mapping) for r in conn.execute(text(sql), params or {}).fetchall()]


def collect_state() -> dict:
    with pg_engine.connect() as conn:
        agen = _fetch(conn, """
            SELECT nama_agen, termin_hari, termin_label, status
              FROM transaksi.agen ORDER BY nama_agen
        """)
        term = _fetch(conn, """
            SELECT hari, kode, deskripsi FROM transaksi.termin ORDER BY hari
        """)
        batch_per_agen = _fetch(conn, """
            SELECT nama_agen,
                   COUNT(*)                    AS batch_count,
                   MIN(termin_hari)            AS min_term,
                   MAX(termin_hari)            AS max_term,
                   MIN(tanggal_mulai)          AS first_start,
                   MAX(tanggal_selesai)        AS last_end
              FROM transaksi.batch
             GROUP BY nama_agen ORDER BY nama_agen
        """)
        staging_per_agen = _fetch(conn, """
            SELECT nama_agen,
                   COUNT(*)                    AS row_count,
                   MIN(tanggal)                AS first_tgl,
                   MAX(tanggal)                AS last_tgl,
                   COUNT(DISTINCT batch_id)    AS distinct_batches
              FROM transaksi.staging_master
             GROUP BY nama_agen ORDER BY nama_agen
        """)
        state = _fetch(conn, """
            SELECT scope, derived_revision, status, updated_at, last_error
              FROM transaksi.derivasi_state ORDER BY scope
        """)

    return {
        "agen": agen,
        "termin": term,
        "batch_per_agen": batch_per_agen,
        "staging_per_agen": staging_per_agen,
        "derivasi_state": state,
    }


def detect_mismatch(state: dict) -> list[dict]:
    """Deteksi agen dengan agen_term != batch_term (root cause bug)."""
    agen_terms = {a["nama_agen"]: a["termin_hari"] for a in state["agen"]}
    out = []
    for b in state["batch_per_agen"]:
        nama = b["nama_agen"]
        agen_t = agen_terms.get(nama)
        if agen_t is None:
            continue
        if b["min_term"] != agen_t or b["max_term"] != agen_t:
            out.append({
                "nama_agen": nama,
                "agen_termin_hari": agen_t,
                "batch_termin_min": b["min_term"],
                "batch_termin_max": b["max_term"],
                "batch_count": b["batch_count"],
                "reason": (
                    "agen_term != batch_term → jatuh_tempo_computed stale "
                    "di view v_ledger_b"
                ),
            })
    return out


def print_summary(state: dict, mismatches: list[dict]) -> None:
    print("=" * 78)
    print("AUDIT STATE DERIVASI — ringkasan")
    print("=" * 78)
    print(f"\nTermin records ({len(state['termin'])}):")
    for t in state["termin"]:
        print(f"  hari={t['hari']:<4} kode={t['kode']:<10} {t['deskripsi']}")
    print(f"\nAgen ({len(state['agen'])}):")
    for a in state["agen"]:
        print(f"  {a['nama_agen']:<25} termin_hari={a['termin_hari']}")
    print(f"\nBatch per agen ({len(state['batch_per_agen'])}):")
    for b in state["batch_per_agen"]:
        print(f"  {b['nama_agen']:<25} n={b['batch_count']:<4} term=[{b['min_term']}..{b['max_term']}]")
    print(f"\nStaging per agen ({len(state['staging_per_agen'])}):")
    for s in state["staging_per_agen"]:
        print(f"  {s['nama_agen']:<25} rows={s['row_count']:<4} batches={s['distinct_batches']}")
    print(f"\nDerivasi state ({len(state['derivasi_state'])}):")
    for d in state["derivasi_state"]:
        print(f"  {d['scope']:<25} status={d['status']:<10} rev={str(d['derived_revision'])[:24]}")
    print(f"\nMISMATCH (agen_term != batch_term): {len(mismatches)}")
    for m in mismatches:
        print(f"  ⚠️  {m['nama_agen']}: agen={m['agen_termin_hari']} "
              f"batch={m['batch_termin_min']}..{m['batch_termin_max']} "
              f"→ {m['reason']}")
    print("=" * 78)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dump", action="store_true",
                   help="Tulis state lengkap sebagai JSON ke stdout.")
    p.add_argument("--detect-mismatch", action="store_true",
                   help="Exit 1 bila ada agen dengan term != batch_term.")
    args = p.parse_args(argv)

    state = collect_state()
    mismatches = detect_mismatch(state)

    if args.dump:
        print(json.dumps(
            {"state": state, "mismatches": mismatches},
            indent=2, default=str,
        ))
        return 0

    print_summary(state, mismatches)
    if args.detect_mismatch and mismatches:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())