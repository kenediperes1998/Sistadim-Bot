# scripts/verify_termin_fix.py
"""Verifikasi perbaikan Request01 poin 1 (termin tidak berefek).

Skenario verifikasi (fail-closed, tanpa asumsi):
  1. Baca state saat ini (agen_term, batch_term_min/max, batch_count).
  2. Bila mismatch dan --force-rederive tidak diberikan → exit 1.
  3. Bila --force-rederive → jalankan DeriveWorker(force=True), lalu
     re-query dan pastikan agen_term == batch_term untuk agen target.
  4. Bila --expected-term diberikan dan tidak cocok dengan agen_term →
     exit 1 dengan pesan eksplisit (bukan asumsi).

Penggunaan:
    # Dry audit
    python -m scripts.verify_termin_fix --agent Puspitex

    # Audit + tegaskan expected term
    python -m scripts.verify_termin_fix --agent Puspitex --expected-term 14

    # Paksa re-derive bila mismatch terdeteksi
    python -m scripts.verify_termin_fix --agent Puspitex --expected-term 14 --force-rederive
"""
from __future__ import annotations
import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine
from src.services.derive_worker import DeriveWorker


def _agent_state(agen: str) -> dict:
    with pg_engine.connect() as conn:
        a = conn.execute(text(
            "SELECT nama_agen, termin_hari FROM transaksi.agen "
            "WHERE nama_agen = :a"
        ), {"a": agen}).fetchone()
        b = conn.execute(text(
            "SELECT COUNT(*) n, MIN(termin_hari) mn, MAX(termin_hari) mx "
            "FROM transaksi.batch WHERE nama_agen = :a"
        ), {"a": agen}).fetchone()
        s = conn.execute(text(
            "SELECT COUNT(*) n FROM transaksi.staging_master "
            "WHERE nama_agen = :a"
        ), {"a": agen}).fetchone()
        d = conn.execute(text(
            "SELECT derived_revision, status FROM transaksi.derivasi_state "
            "WHERE scope = :s"
        ), {"s": f"agen:{agen}"}).fetchone()
    return {
        "agen_term": int(a.termin_hari) if a and a.termin_hari is not None else None,
        "batch_n": int(b.n) if b else 0,
        "batch_term_min": int(b.mn) if b and b.mn is not None else None,
        "batch_term_max": int(b.mx) if b and b.mx is not None else None,
        "staging_n": int(s.n) if s else 0,
        "derived_revision": str(d.derived_revision) if d else None,
        "status": str(d.status) if d else None,
    }


def _report(agen: str, state: dict) -> dict:
    mism = (
        state["agen_term"] is not None
        and state["batch_n"] > 0
        and (state["batch_term_min"] != state["agen_term"]
             or state["batch_term_max"] != state["agen_term"])
    )
    print(f"\n[{agen}]")
    print(f"  staging_master : {state['staging_n']} baris")
    print(f"  transaksi.agen : termin_hari = {state['agen_term']}")
    print(f"  transaksi.batch: {state['batch_n']} baris, "
          f"term=[{state['batch_term_min']}..{state['batch_term_max']}]")
    print(f"  derivasi_state : status={state['status']}, "
          f"rev={str(state['derived_revision'])[:32]}")
    if mism:
        print(f"  ⚠️  MISMATCH: agen_term={state['agen_term']} "
              f"vs batch_term=[{state['batch_term_min']}..{state['batch_term_max']}]")
    else:
        print(f"  ✅ batch_term == agen_term")
    return {"mismatch": mism}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--agent", required=True, help="Nama agen (mis. Puspitex)")
    p.add_argument("--expected-term", type=int, default=None,
                   help="Jika diset, verifikasi agen_term == value.")
    p.add_argument("--force-rederive", action="store_true",
                   help="Paksa derive_agen(force=True) jika mismatch.")
    args = p.parse_args(argv)

    st0 = _agent_state(args.agent)
    r0 = _report(args.agent, st0)

    if args.expected_term is not None:
        if st0["agen_term"] != args.expected_term:
            print(f"\n❌ FAIL: agen_term={st0['agen_term']} "
                  f"!= expected={args.expected_term}.\n"
                  f"   Perbaiki termin di transaksi.agen terlebih dahulu "
                  f"(mis. via set_termin_hari atau UPDATE).")
            return 2

    if not r0["mismatch"]:
        print(f"\n✅ {args.agent}: TIDAK ada mismatch — termin efektif konsisten.")
        return 0

    if not args.force_rederive:
        print(f"\n❌ MISMATCH terdeteksi. Jalankan dengan --force-rederive "
              f"untuk memicu derive_agen(force=True).")
        return 1

    print(f"\n→ Menjalankan DeriveWorker().derive_agen({args.agent!r}, force=True)...")
    result = DeriveWorker(pg_engine).derive_agen(args.agent, force=True)
    print(f"   result: {result}")

    st1 = _agent_state(args.agent)
    r1 = _report(args.agent, st1)
    if r1["mismatch"]:
        print(f"\n❌ FAIL: setelah force re-derive masih mismatch.")
        return 1

    print(f"\n✅ PASS: setelah force re-derive, batch_term == agen_term "
          f"({st1['agen_term']}) — jatuh_tempo_computed akan memakai "
          f"termin {st1['agen_term']} hari.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())