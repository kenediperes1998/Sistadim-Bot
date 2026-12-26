"""Seed gap di 3 tabel: intent_command, parameter_grammar, filter_grammar.

Berdasarkan audit `Testing/audit_intent_vs_list_chat.py` dan seed statis
di `scripts/db/seed_intent_registry.py`.

Sumber seed:
  - intent_command   : _static_commands() + _EXTRA_COMMANDS
  - parameter_grammar: _PARAM_GRAMMAR_SEED
  - filter_grammar   : _FILTER_GRAMMAR_SEED (lokal — hanya pattern
                       yang TIDAK di-handle static qf._regex_parse_nlq,
                       agar tidak override perilaku statis)

Mode:
    --dry-run  (default)  : tampilkan diff, TIDAK menulis
    --commit              : tulis DB

Contoh:
    python -m Testing.seed_intent_gaps --dry-run
    python -m Testing.seed_intent_gaps --commit
    python -m Testing.seed_intent_gaps --commit --table intent_command
    python -m Testing.seed_intent_gaps --commit --table parameter_grammar --force

Batasan:
    - Tidak mengubah codebase.
    - Tidak menyentuh intent_pattern / lexicon / intent_synonym / intent_trigger.
    - CHECK handler_method diperluas otomatis (idempotent) via
      seed_intent_registry._alter_handler_method_check.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import defaultdict
from pathlib import Path

# --- resolve root project (walk-up sampai ketemu src/) ---
_HERE = Path(__file__).resolve()
ROOT = _HERE
while ROOT.parent != ROOT and not (ROOT / "src").is_dir():
    ROOT = ROOT.parent
if not (ROOT / "src").is_dir():
    raise SystemExit(f"Tidak dapat menemukan root project dari {_HERE}")
sys.path.insert(0, str(ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("seed_intent_gaps")


# ============================================================
# FILTER GRAMMAR SEED
# ============================================================
# Hanya pattern yang TIDAK di-handle oleh
# `src/services/query_filter.py::_regex_parse_nlq` (static).
# Alasan: `find_filters()` di qf.py menggabungkan static + DB
# dengan `merged.update(db_filters)` → DB MENANG. Menambah pattern
# untuk key yang sudah ada di static berisiko mengubah perilaku.
#
# Key di bawah ini BELUM di-handle static, sehingga aman:
#   min_saldo, max_saldo, min_sisa_piutang, max_sisa_piutang,
#   rate, hari_lewat
#
# Transform & extract_group harus kompatibel dengan
# `IntentRegistry._SAFE_TRANSFORMS` dan `_apply_transform`.
_FILTER_GRAMMAR_SEED: list[dict] = [
    {"filter_key": "min_saldo",
     "pattern": (r"\b(?:saldo|komisi)\s+"
                 r"(?:di\s*atas|lebih\s*dari|min(?:imal)?|>=?)\s*"
                 r"(?:rp\s*)?([\d.,]+(?:\s*(?:miliar|milyar|juta|jt|ribu|rb))?)\b"),
     "priority": 50, "transform": "identity", "extract_group": 1},
    {"filter_key": "max_saldo",
     "pattern": (r"\b(?:saldo|komisi)\s+"
                 r"(?:di\s*bawah|kurang\s*dari|max(?:imal)?|<=?)\s*"
                 r"(?:rp\s*)?([\d.,]+(?:\s*(?:miliar|milyar|juta|jt|ribu|rb))?)\b"),
     "priority": 50, "transform": "identity", "extract_group": 1},
    {"filter_key": "min_sisa_piutang",
     "pattern": (r"\bsisa\s+(?:piutang|tagihan)\s+"
                 r"(?:di\s*atas|lebih\s*dari|min(?:imal)?|>=?)\s*"
                 r"(?:rp\s*)?([\d.,]+(?:\s*(?:miliar|milyar|juta|jt|ribu|rb))?)\b"),
     "priority": 50, "transform": "identity", "extract_group": 1},
    {"filter_key": "max_sisa_piutang",
     "pattern": (r"\bsisa\s+(?:piutang|tagihan)\s+"
                 r"(?:di\s*bawah|kurang\s*dari|max(?:imal)?|<=?)\s*"
                 r"(?:rp\s*)?([\d.,]+(?:\s*(?:miliar|milyar|juta|jt|ribu|rb))?)\b"),
     "priority": 50, "transform": "identity", "extract_group": 1},
    {"filter_key": "rate",
     "pattern": r"\bkomisi\s+rate\s+(?:rp\s*)?([\d.,]+)\b",
     "priority": 40, "transform": "identity", "extract_group": 1},
    {"filter_key": "hari_lewat",
     "pattern": (r"\b(?:overdue|lewat\s+jatuh\s+tempo)\s+"
                 r"(?:di\s*atas|lebih\s*dari|min(?:imal)?|>=?)\s*"
                 r"(\d{1,3})\s*hari\b"),
     "priority": 50, "transform": "identity", "extract_group": 1},
]


# ============================================================
# HELPERS
# ============================================================
def _dedupe_param_seed(rows: list[dict]) -> list[dict]:
    """Deduplikasi (parameter_type, pattern) — seed menyimpan duplikat."""
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for r in rows:
        key = (r["parameter_type"], r["pattern"])
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


# ============================================================
# INTENT_COMMAND
# ============================================================
def _handle_intent_command(conn, dry: bool) -> int:
    from scripts.db.seed_intent_registry import (
        _static_commands,
        _EXTRA_COMMANDS,
    )

    expected: list[tuple] = []
    for (k, h, m, p) in _static_commands():
        expected.append((k, h, m, p, {}))
    for row in _EXTRA_COMMANDS:
        k, h, m, p = row[0], row[1], row[2], row[3]
        kw = row[4] if len(row) > 4 else {}
        expected.append((k, h, m, p, kw))

    existing = {
        r[0] for r in conn.execute(
            text("SELECT intent_key FROM security.intent_command")
        )
    }
    missing = [e for e in expected if e[0] not in existing]

    log.info(
        "[intent_command] expected=%d existing=%d missing=%d",
        len(expected), len(existing), len(missing),
    )
    if not missing:
        log.info("[intent_command] tidak ada gap.")
        return 0

    for k, h, m, p, _ in missing[:15]:
        cls = h.split(":")[-1] if ":" in h else h
        log.info("  + %-42s → %s::%s (perm=%s)", k, cls, m, p)
    if len(missing) > 15:
        log.info("  ... dan %d lainnya", len(missing) - 15)

    if dry:
        return len(missing)

    # FK: pastikan intent_key ada
    for k, *_ in missing:
        conn.execute(text("""
            INSERT INTO security.intent
                (intent_key, claude_schema, command, description, is_active)
            VALUES (:k, NULL, NULL,
                    'seeded by Testing/seed_intent_gaps', TRUE)
            ON CONFLICT (intent_key) DO NOTHING
        """), {"k": k})

    for k, h, m, p, kw in missing:
        conn.execute(text("""
            INSERT INTO security.intent_command
                (intent_key, handler_class, handler_method, permission_code,
                 extra_kwargs, audit_required, is_active)
            VALUES (:k, :hc, :hm, :perm, CAST(:kw AS JSONB), FALSE, TRUE)
            ON CONFLICT (intent_key) DO UPDATE SET
                handler_class    = EXCLUDED.handler_class,
                handler_method   = EXCLUDED.handler_method,
                permission_code  = EXCLUDED.permission_code,
                extra_kwargs     = EXCLUDED.extra_kwargs,
                is_active        = TRUE
        """), {
            "k": k, "hc": h, "hm": m, "perm": p,
            "kw": json.dumps(kw or {}),
        })

    log.info("[intent_command] INSERT %d baris.", len(missing))
    return len(missing)


# ============================================================
# PARAMETER_GRAMMAR
# ============================================================
def _handle_parameter_grammar(conn, dry: bool, force: bool) -> int:
    from scripts.db.seed_intent_registry import _PARAM_GRAMMAR_SEED

    seed = _dedupe_param_seed(_PARAM_GRAMMAR_SEED)
    by_ptype: dict[str, list[dict]] = defaultdict(list)
    for row in seed:
        by_ptype[row["parameter_type"]].append(row)

    current: dict[str, list[str]] = defaultdict(list)
    for r in conn.execute(text(
        "SELECT parameter_type, pattern "
        "  FROM security.parameter_grammar WHERE is_active"
    )):
        current[r[0]].append(r[1])

    needs_rewrite: dict[str, dict] = {}
    for ptype, rows in by_ptype.items():
        expected_pats = sorted({row["pattern"] for row in rows})
        current_pats = sorted(set(current.get(ptype, [])))
        if force or expected_pats != current_pats:
            needs_rewrite[ptype] = {
                "expected": len(expected_pats),
                "current": len(current_pats),
            }

    log.info(
        "[parameter_grammar] ptype_seed=%d ptype_diff=%d",
        len(by_ptype), len(needs_rewrite),
    )
    if not needs_rewrite:
        log.info("[parameter_grammar] tidak ada gap.")
        return 0

    for ptype, d in sorted(needs_rewrite.items()):
        log.info(
            "  ~ %-42s current=%-3d expected=%d",
            ptype, d["current"], d["expected"],
        )

    if dry:
        return sum(d["expected"] for d in needs_rewrite.values())

    for ptype in needs_rewrite:
        # Ganti seluruh baris untuk ptype ini (idempotent, konsisten
        # dengan `seed_intent_registry._seed_parameter_grammar`).
        conn.execute(text(
            "DELETE FROM security.parameter_grammar "
            "WHERE parameter_type = :pt"
        ), {"pt": ptype})
        for row in by_ptype[ptype]:
            conn.execute(text("""
                INSERT INTO security.parameter_grammar
                    (parameter_type, pattern, priority, transform,
                     extract_group, is_active, language)
                VALUES (:pt, :pat, :prio, :tr, :eg, TRUE, 'id')
            """), {
                "pt": row["parameter_type"], "pat": row["pattern"],
                "prio": row["priority"], "tr": row["transform"],
                "eg": row["extract_group"],
            })

    total = sum(d["expected"] for d in needs_rewrite.values())
    log.info(
        "[parameter_grammar] REWRITE %d ptype (%d baris).",
        len(needs_rewrite), total,
    )
    return total


# ============================================================
# FILTER_GRAMMAR
# ============================================================
def _handle_filter_grammar(conn, dry: bool) -> int:
    current = set()
    for r in conn.execute(text(
        "SELECT filter_key, pattern "
        "  FROM security.filter_grammar WHERE is_active"
    )):
        current.add((r[0], r[1]))

    missing = [
        e for e in _FILTER_GRAMMAR_SEED
        if (e["filter_key"], e["pattern"]) not in current
    ]

    log.info(
        "[filter_grammar] expected=%d existing=%d missing=%d",
        len(_FILTER_GRAMMAR_SEED), len(current), len(missing),
    )
    if not missing:
        log.info("[filter_grammar] tidak ada gap.")
        return 0

    for e in missing:
        log.info("  + %-20s ← %s", e["filter_key"], e["pattern"][:72])

    if dry:
        return len(missing)

    for e in missing:
        conn.execute(text("""
            INSERT INTO security.filter_grammar
                (filter_key, pattern, priority, transform,
                 extract_group, is_active, created_at)
            VALUES (:fk, :pat, :prio, :tr, :eg, TRUE, now())
        """), {
            "fk": e["filter_key"], "pat": e["pattern"],
            "prio": e["priority"], "tr": e["transform"],
            "eg": e["extract_group"],
        })

    log.info("[filter_grammar] INSERT %d baris.", len(missing))
    return len(missing)


# ============================================================
# MAIN
# ============================================================
def _reset_cache() -> None:
    try:
        from src.services.intent_registry import reset_registry
        reset_registry()
        log.info("IntentRegistry cache di-reset.")
    except Exception as e:  # noqa: BLE001
        log.warning("Reset cache gagal: %s", e)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--commit", action="store_true",
                   help="Tulis DB (default: dry-run).")
    p.add_argument(
        "--table",
        choices=["intent_command", "parameter_grammar",
                 "filter_grammar", "all"],
        default="all",
    )
    p.add_argument("--force", action="store_true",
                   help="Paksa rewrite SEMUA ptype di seed "
                        "(parameter_grammar).")
    args = p.parse_args(argv)

    dry = not args.commit
    total = 0

    with pg_engine.begin() as conn:
        if not dry:
            # idempotent — pastikan CHECK handler_method mencakup
            # semua method di _EXTRA_COMMANDS.
            from scripts.db.seed_intent_registry import (
                _alter_handler_method_check,
            )
            _alter_handler_method_check(conn)

        if args.table in ("intent_command", "all"):
            total += _handle_intent_command(conn, dry)
        if args.table in ("parameter_grammar", "all"):
            total += _handle_parameter_grammar(conn, dry, args.force)
        if args.table in ("filter_grammar", "all"):
            total += _handle_filter_grammar(conn, dry)

    if not args.commit:
        log.info(
            "=== DRY-RUN — total %d baris akan ditulis. "
            "Tambah --commit untuk menulis. ===", total,
        )
    else:
        log.info("=== SELESAI — %d baris ditulis. ===", total)
        _reset_cache()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())