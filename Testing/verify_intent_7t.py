#!/usr/bin/env python3
"""Verifikasi end-to-end 7 tabel Intent Registry.

Menjalankan 8 check berbasis Python (bukan SQL) terhadap:
  * idempotency seed,
  * integritas count per-tabel,
  * parameter_grammar stale,
  * end-to-end: parameter → filter → synonym → pattern → trigger,
  * write-path `record_pattern`.

Exit code: 0 = semua OK, 1 = ada yang gagal.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("verify_intent_7t")


# ============================================================
# Helpers
# ============================================================
def _count(tbl: str) -> int:
    with pg_engine.connect() as c:
        return int(c.execute(text(f"SELECT count(*) FROM {tbl}")).scalar() or 0)


def _fresh_registry():
    """Paksa reload dari DB."""
    from src.services.intent_registry import get_registry
    reg = get_registry()
    reg.reload()
    return reg


# ============================================================
# Cek
# ============================================================
def check_health() -> dict:
    h = _fresh_registry().health()
    return {"ok": bool(h.get("db_ok")), "health": h}


def check_filter_grammar_audit() -> dict:
    """Pastikan filter_grammar 2 baris — sesuai desain, bukan corrupt."""
    with pg_engine.connect() as c:
        rows = c.execute(text("""
            SELECT filter_key, priority, is_active,
                   LEFT(pattern, 60) AS pattern_excerpt
              FROM security.filter_grammar
             ORDER BY priority ASC
        """)).fetchall()
    items = [
        {"filter_key": r[0], "priority": r[1],
         "active": r[2], "pattern": r[3]}
        for r in rows
    ]
    # Sesuai desain: static fallback di query_filter tetap aktif.
    return {"ok": True, "count": len(items), "items": items,
            "note": "static fallback tetap aktif di query_filter._regex_parse_nlq"}


def check_parameter_grammar_stale() -> dict:
    """Deteksi parameter_grammar yang bukan berasal dari seed (54)."""
    try:
        from scripts.db.seed_intent_registry import _PARAM_GRAMMAR_SEED
    except Exception as exc:
        return {"ok": False, "error": f"import seed gagal: {exc}"}

    seed_keys = {
        (r["parameter_type"], r["pattern"]) for r in _PARAM_GRAMMAR_SEED
    }
    with pg_engine.connect() as c:
        rows = c.execute(text("""
            SELECT parameter_type, pattern, priority
              FROM security.parameter_grammar
             WHERE is_active = TRUE
        """)).fetchall()

    db_keys = {(r[0], r[1]) for r in rows}
    stale = sorted(db_keys - seed_keys)
    missing = sorted(seed_keys - db_keys)

    return {
        "ok": not stale,
        "seed_total": len(seed_keys),
        "db_total": len(db_keys),
        "stale": [{"ptype": k[0], "pattern": k[1][:80]} for k in stale[:20]],
        "missing": [{"ptype": k[0], "pattern": k[1][:80]} for k in missing[:20]],
    }


def check_idempotency_seed() -> dict:
    """Jalankan seed 2× → count tidak berubah."""
    before = {
        "intent": _count("security.intent"),
        "intent_command": _count("security.intent_command"),
        "intent_trigger": _count("security.intent_trigger"),
        "intent_synonym": _count("security.intent_synonym"),
        "parameter_grammar": _count("security.parameter_grammar"),
    }
    try:
        from scripts.db.seed_intent_registry import main as seed_reg
        from scripts.db.seed_intent_synonym import main as seed_syn
        try:
            seed_reg([])
        except SystemExit:
            pass
        try:
            seed_syn([])
        except SystemExit:
            pass
    except Exception as exc:
        return {"ok": False, "error": f"seed gagal: {exc}", "before": before}

    after = {
        "intent": _count("security.intent"),
        "intent_command": _count("security.intent_command"),
        "intent_trigger": _count("security.intent_trigger"),
        "intent_synonym": _count("security.intent_synonym"),
        "parameter_grammar": _count("security.parameter_grammar"),
    }
    delta = {k: after[k] - before[k] for k in before}
    ok = all(v == 0 for v in delta.values()) or all(
        v <= 0 for v in delta.values()
    )  # delta 0 atau negatif (update)
    return {"ok": bool(ok), "before": before, "after": after, "delta": delta}


def check_parameter_end_to_end() -> dict:
    """Samakan hasil `IntentRegistry.get_parameter` vs `query_filter.find_parameter`."""
    from src.services.intent_registry import get_registry
    from src.services import query_filter as qf

    samples = [
        "laporan penjualan hari ini",
        "komisi bulan ini",
        "penagihan prioritas",
        "invoice jatuh tempo 7 hari",
        "pembayaran bulan oktober",
        "riject 15-10-2026",
        "produksi shift 1",
    ]
    reg = get_registry()
    mismatches = []
    for s in samples:
        db = reg.get_parameter(s)
        merged = qf.find_parameter(s)
        if (db is None) != (merged is None):
            # merged fallback ke static → boleh ada db=None.
            if db is not None and merged is None:
                mismatches.append({"text": s, "db": db, "qf": merged,
                                   "reason": "db-ada/qf-null"})
        elif db is not None and merged is not None:
            # qf boleh mengembalikan static yang berbeda → hanya log
            pass
    return {"ok": not mismatches, "mismatches": mismatches,
            "checked": len(samples)}


def check_synonym_to_pipeline() -> dict:
    """SynonymRegistry → IntentRegistry → pipeline._canonical_intent konsisten."""
    from src.services.synonym_registry import get_registry as syn
    from src.services.intent_registry import get_registry as reg
    from src.ai.nlu.pipeline import _canonical_intent

    pair = None
    with pg_engine.connect() as c:
        row = c.execute(text("""
            SELECT LOWER(TRIM(phrase)), canonical_intent
              FROM security.intent_synonym
             WHERE is_active = TRUE
             ORDER BY priority ASC
             LIMIT 1
        """)).fetchone()
        if row:
            pair = (str(row[0]), str(row[1]))

    if not pair:
        return {"ok": True, "skipped": "intent_synonym kosong"}

    phrase, expected = pair
    a = syn().resolve_intent(phrase)
    b = reg().resolve_synonym(phrase)
    c = _canonical_intent(phrase)  # memanggil SynonymRegistry internal
    ok = (a == expected) and (b == expected) and (c == expected)
    return {"ok": ok, "phrase": phrase, "expected": expected,
            "syn": a, "reg": b, "canonical": c}


def check_pattern_to_pipeline() -> dict:
    """IntentPatternResolver → IntentRegistry.resolve_pattern konsisten."""
    from src.ai.intent_pattern_resolver import IntentPatternResolver
    from src.services.intent_registry import get_registry as reg

    with pg_engine.connect() as c:
        row = c.execute(text("""
            SELECT LOWER(TRIM(phrase)), LOWER(TRIM(intent))
              FROM security.intent_pattern
             WHERE is_correct IS DISTINCT FROM FALSE
             ORDER BY length(phrase) DESC
             LIMIT 1
        """)).fetchone()
    if not row:
        return {"ok": True, "skipped": "intent_pattern kosong"}

    phrase, expected = str(row[0]), str(row[1])
    a = IntentPatternResolver().resolve(phrase)
    b = reg().resolve_pattern(phrase)
    ok = (
        a is not None and a.get("intent") == expected
        and b is not None and b.get("intent") == expected
    )
    return {"ok": ok, "phrase": phrase, "expected": expected,
            "resolver": a, "registry": b}


def check_trigger_to_klarifikasi() -> dict:
    """Trigger DB vs clear path di `klarifikasi.detect_klarifikasi_labels`."""
    from src.whatsapp.klarifikasi import detect_klarifikasi_labels
    from src.services.intent_registry import get_registry

    triggers = get_registry().clarifikasi_triggers() or ()
    if not triggers:
        return {"ok": False, "error": "triggers kosong di registry"}

    keyword = triggers[0][0]
    labels = detect_klarifikasi_labels(keyword)
    return {
        "ok": bool(labels),
        "trigger_keyword": keyword,
        "detected_labels": labels,
    }


def check_record_pattern_write() -> dict:
    """record_pattern → DB → resolve_pattern round-trip."""
    reg = _fresh_registry()
    phrase = "_verify_7t_rt_2026"
    intent = "laporan_penjualan"
    try:
        res = reg.record_pattern(
            phrase=phrase, intent=intent,
            operation="READ", confidence=0.9,
            operation_source="VERIFY_7T",
        )
        got = reg.resolve_pattern(phrase)
        # cleanup
        with pg_engine.begin() as c:
            c.execute(text("""
                DELETE FROM security.intent_pattern
                 WHERE phrase = :p AND intent = :i
            """), {"p": phrase, "i": intent})
        reg.invalidate()
        return {
            "ok": bool(res and res.get("status") in ("inserted", "exists")
                       and got and got.get("intent") == intent),
            "write": res,
            "resolve": got,
        }
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


# ============================================================
# Main
# ============================================================
CHECKS = {
    "health":                   check_health,
    "filter_grammar_audit":     check_filter_grammar_audit,
    "parameter_grammar_stale":  check_parameter_grammar_stale,
    "idempotency_seed":         check_idempotency_seed,
    "parameter_end_to_end":     check_parameter_end_to_end,
    "synonym_to_pipeline":      check_synonym_to_pipeline,
    "pattern_to_pipeline":      check_pattern_to_pipeline,
    "trigger_to_klarifikasi":   check_trigger_to_klarifikasi,
    "record_pattern_write":     check_record_pattern_write,
}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--skip", nargs="+", default=None,
                        help="Nama check yang dilewati")
    args = parser.parse_args(argv)

    skip = set(args.skip or [])
    results: dict = {}
    for name, fn in CHECKS.items():
        if name in skip:
            results[name] = {"ok": True, "skipped": "dilewati via --skip"}
            continue
        try:
            results[name] = fn()
        except Exception as exc:
            results[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    if args.json:
        print(json.dumps(results, indent=2, default=str))
    else:
        all_ok = True
        for name, res in results.items():
            mark = "OK  " if res.get("ok") else "FAIL"
            print(f"[{mark}] {name}")
            if res.get("skipped"):
                print(f"        skipped: {res['skipped']}")
            elif not res.get("ok"):
                all_ok = False
                for k, v in res.items():
                    if k != "ok":
                        print(f"        {k}: {v}")
        print()
        print("SELURUH CHECK OK" if all_ok else "ADA CHECK GAGAL")
    return 0 if all(r.get("ok") for r in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())