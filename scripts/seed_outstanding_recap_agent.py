"""Seed DB-driven dispatch untuk fitur "rekap outstanding semua agen".

Menambahkan baris ke PostgreSQL (bukan ke Spreadsheet A):
  1. security.intent              → master intent (outstanding_recap_agents)
  2. security.intent_command      → handler (InvoiceReport.outstanding_by_agent)
  3. security.parameter_grammar   → 1 pattern (priority 15)
  4. security.intent_synonym      → 5 sinonim (opsional)

Sumber data: rekap_outstanding_invoice_semua_agen.txt (root project).

Prerequisite:
    Constraint `intent_command_handler_method_check` harus sudah memuat
    'outstanding_by_agent'. Jalankan dulu (bila belum):
        python -m scripts.seed_intent_registry --commit

Mode:
    (default)  : dry-run preview
    --commit   : tulis DB
    --revert   : hapus baris yang dikelola file ini
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
if not (_ROOT / "src").is_dir():
    raise SystemExit(f"Tidak dapat menemukan root project dari {_HERE}")
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("seed_outstanding_recap_agent")


# ============================================================
# Definisi data (sumber: rekap_outstanding_invoice_semua_agen.txt)
# ============================================================
# [PATCH] Pattern alt-1 di file asli: `semua\s+agen` -> `semua\s+(?:agen|invoice)`
# agar trigger #2 file ("rekap outstanding semua invoice") ikut match.
_PATTERN = (
    r"\brekap\s+outstanding\s+(?:agen|invoice|semua\s+(?:agen|invoice))\b"
    r"|\boutstanding\s+(?:semua\s+agen|per\s+agen)\b"
    r"|\b(?:ringkasan|total|list|daftar)\s+outstanding\s+agen\b"
    r"|\bsisa\s+tagihan\s+semua\s+agen\b"
    r"|\bpiutang\s+per\s+agen\b"
)

_INTENTS: list[dict] = [
    {
        "intent_key": "outstanding_recap_agents",
        "command": "rekap outstanding agen",
        "description": "Rekap outstanding invoice per agen (format kartu)",
    },
]

_INTENT_COMMANDS: list[dict] = [
    {
        "intent_key": "outstanding_recap_agents",
        "handler_class": "src.reports.invoice_report:InvoiceReport",
        "handler_method": "outstanding_by_agent",
        "permission_code": "invoice.read",
        "extra_kwargs": {},
    },
]

_PARAM_GRAMMAR: list[dict] = [
    {
        "parameter_type": "outstanding_recap_agents",
        "pattern": _PATTERN,
        "priority": 15,          # < 22 (existing `outstanding`), agar dievaluasi dulu
        "transform": "identity",
        "extract_group": 0,
    },
]

_INTENT_SYNONYM: list[tuple[str, str, int]] = [
    ("rekap outstanding",      "outstanding_recap_agents", 40),
    ("outstanding agen",       "outstanding_recap_agents", 40),
    ("outstanding per agen",   "outstanding_recap_agents", 40),
    ("total outstanding agen", "outstanding_recap_agents", 40),
    ("piutang per agen",       "outstanding_recap_agents", 40),
]


# ============================================================
# Helpers
# ============================================================
def _constraint_allows(conn, method: str) -> bool:
    """True bila CHECK constraint `intent_command_handler_method_check`
    memuat `method` (atau constraint tidak ada sama sekali)."""
    row = conn.execute(text("""
        SELECT pg_get_constraintdef(c.oid)
          FROM pg_constraint c
          JOIN pg_class t     ON t.oid = c.conrelid
          JOIN pg_namespace n ON n.oid = t.relnamespace
         WHERE n.nspname = 'security'
           AND t.relname = 'intent_command'
           AND c.conname = 'intent_command_handler_method_check'
    """)).fetchone()
    if row is None:
        return True
    return f"'{method}'" in str(row[0] or "")


def _preview(conn) -> None:
    print("=== PREVIEW ===")
    key = "outstanding_recap_agents"

    row = conn.execute(text(
        "SELECT 1 FROM security.intent WHERE intent_key = :k"
    ), {"k": key}).fetchone()
    print(f"  intent             : {'[EXISTS]' if row else '[NEW]'}  (intent_key={key!r})")

    row = conn.execute(text(
        "SELECT handler_class, handler_method "
        "FROM security.intent_command WHERE intent_key = :k"
    ), {"k": key}).fetchone()
    print(
        f"  intent_command     : "
        f"{'[EXISTS] ' + row[0] + '::' + row[1] if row else '[NEW]'}"
    )

    row = conn.execute(text(
        "SELECT COUNT(*) FROM security.parameter_grammar "
        "WHERE parameter_type = :pt"
    ), {"pt": key}).fetchone()
    print(f"  parameter_grammar  : {int(row[0])} row(s) existing (ptype={key!r})")

    row = conn.execute(text("""
        SELECT COUNT(*) FROM security.intent_synonym
         WHERE canonical_intent = :c
    """), {"c": key}).fetchone()
    print(f"  intent_synonym     : {int(row[0])} row(s) existing "
          f"(kandidat baru: {len(_INTENT_SYNONYM)})")

    ok = _constraint_allows(conn, "outstanding_by_agent")
    print(f"  constraint handler : {'OK' if ok else 'MISSING (lihat Prerequisite)'}")


def _apply(conn) -> int:
    if not _constraint_allows(conn, "outstanding_by_agent"):
        raise SystemExit(
            "BLOCKED: constraint `intent_command_handler_method_check` "
            "belum memuat 'outstanding_by_agent'.\n"
            "Jalankan dulu:\n"
            "  python -m scripts.seed_intent_registry --commit\n"
            "lalu ulangi perintah ini."
        )

    written = 0

    for i in _INTENTS:
        conn.execute(text("""
            INSERT INTO security.intent
                (intent_key, claude_schema, command, description, is_active)
            VALUES (:k, NULL, :c, :d, TRUE)
            ON CONFLICT (intent_key) DO NOTHING
        """), {"k": i["intent_key"], "c": i["command"], "d": i["description"]})
        written += 1

    for e in _INTENT_COMMANDS:
        conn.execute(text("""
            INSERT INTO security.intent_command
                (intent_key, handler_class, handler_method, permission_code,
                 params_model, extra_kwargs, audit_required, is_active)
            VALUES (:k, :hc, :hm, :perm, NULL, CAST(:kw AS JSONB), FALSE, TRUE)
            ON CONFLICT (intent_key) DO UPDATE SET
                handler_class    = EXCLUDED.handler_class,
                handler_method   = EXCLUDED.handler_method,
                permission_code  = EXCLUDED.permission_code,
                params_model     = EXCLUDED.params_model,
                extra_kwargs     = EXCLUDED.extra_kwargs,
                audit_required   = EXCLUDED.audit_required,
                is_active        = TRUE
        """), {
            "k":    e["intent_key"],
            "hc":   e["handler_class"],
            "hm":   e["handler_method"],
            "perm": e["permission_code"],
            "kw":   "{}",
        })
        written += 1

    for e in _PARAM_GRAMMAR:
        conn.execute(text(
            "DELETE FROM security.parameter_grammar "
            " WHERE parameter_type = :pt AND pattern = :pat"
        ), {"pt": e["parameter_type"], "pat": e["pattern"]})
        conn.execute(text("""
            INSERT INTO security.parameter_grammar
                (parameter_type, pattern, priority, transform,
                 extract_group, is_active, language)
            VALUES (:pt, :pat, :prio, :tr, :eg, TRUE, 'id')
        """), {
            "pt":   e["parameter_type"],
            "pat":  e["pattern"],
            "prio": e["priority"],
            "tr":   e["transform"],
            "eg":   e["extract_group"],
        })
        written += 1

    for phrase, canon, prio in _INTENT_SYNONYM:
        conn.execute(text("""
            INSERT INTO security.intent_synonym
                (phrase, canonical_intent, priority, is_active)
            VALUES (:p, :c, :prio, TRUE)
            ON CONFLICT (phrase, canonical_intent) DO NOTHING
        """), {"p": phrase, "c": canon, "prio": prio})
        written += 1

    return written


def _revert(conn) -> int:
    n = 0
    for e in _PARAM_GRAMMAR:
        r = conn.execute(text(
            "DELETE FROM security.parameter_grammar "
            " WHERE parameter_type = :pt AND pattern = :pat"
        ), {"pt": e["parameter_type"], "pat": e["pattern"]})
        n += int(r.rowcount or 0)

    for phrase, canon, _ in _INTENT_SYNONYM:
        r = conn.execute(text(
            "DELETE FROM security.intent_synonym "
            " WHERE phrase = :p AND canonical_intent = :c"
        ), {"p": phrase, "c": canon})
        n += int(r.rowcount or 0)

    for e in _INTENT_COMMANDS:
        r = conn.execute(text(
            "DELETE FROM security.intent_command WHERE intent_key = :k"
        ), {"k": e["intent_key"]})
        n += int(r.rowcount or 0)

    for i in _INTENTS:
        r = conn.execute(text(
            "DELETE FROM security.intent WHERE intent_key = :k"
        ), {"k": i["intent_key"]})
        n += int(r.rowcount or 0)
    return n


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
    g = p.add_mutually_exclusive_group()
    g.add_argument("--commit", action="store_true", help="Tulis ke DB.")
    g.add_argument("--revert", action="store_true",
                   help="Hapus baris yang dikelola file ini.")
    args = p.parse_args(argv)

    with pg_engine.begin() as conn:
        if args.revert:
            n = _revert(conn)
            log.info("REVERT — %d baris dihapus.", n)
            _reset_cache()
            return 0

        _preview(conn)

        if not args.commit:
            log.info("=== DRY-RUN — tambahkan --commit untuk menulis. ===")
            return 0

        n = _apply(conn)
        log.info("=== SELESAI — %d baris ditulis. ===", n)
        _reset_cache()

    log.info("Verifikasi: python -m scripts.db.verify_outstanding_recap_agent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())