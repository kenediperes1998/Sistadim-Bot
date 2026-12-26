# scripts/db/verify_keyword_scenarios.py
"""Verifikasi coverage keyword.xlsx terhadap security.* (Python, bukan SQL).

[FIX-BUG-DUE-TODAY]
    Menambah ekspektasi `invoice_due_today` pada PARAMETER_GRAMMAR dan
    cek konsistensi wiring: parameter_grammar → intent (active) →
    intent_command (handler_method='due_today') → CHECK constraint.

[FIX-BUG-INVOICE-NAME]
    Menambah functional test regex yang membuktikan pattern fallback
    `nama_customer` (priority 60, seed_filter_grammar.py) mengekstrak
    "pak ovral" dari "laporan invoice pak ovral" TANPA mengganggu
    pattern registry (priority 45) pada "laporan invoice agen pak ovral".

[FIX-CROSS-SEED]
    Menambah cek union `filter_grammar` dari dua source seed.

Penggunaan:
    python -m scripts.db.verify_keyword_scenarios
    python -m scripts.db.verify_keyword_scenarios --strict   # exit!=0 bila ada FAIL
"""
from __future__ import annotations
import argparse, logging, re, sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("verify_keyword_scenarios")


# ---------------------------------------------------------------
# Harapan parameter_type per kategori (dari kolom method_command
# keyword.xlsx, hanya baris yang `generate(...)` atau `due_*`).
# ---------------------------------------------------------------
EXPECTED_PARAM_TYPES: dict[str, set[str]] = {
    "01 Laporan Produksi": {
        "today", "yesterday", "date", "day", "last_days", "range",
        "today_shift", "yesterday_shift", "today_product",
        "yesterday_product", "month",
    },
    "02 Laporan Pengiriman": {
        "today", "yesterday", "date", "day", "last_days", "range",
    },
    # [FIX-BUG-DUE-TODAY] keyword.xlsx 04-3
    "04 Laporan Jatuh Tempo (due_today)": {"invoice_due_today"},
}

# Sinonim yang WAJIB (intent_synonym) per kategori.
EXPECTED_SYNONYMS: dict[str, set[str]] = {
    "09 Laporan Penagihan": {"penagihan", "laporan penagihan"},
}


# ---------------------------------------------------------------
# DB fetchers
# ---------------------------------------------------------------
def _fetch_param_types(conn) -> set[str]:
    rows = conn.execute(text("""
        SELECT DISTINCT parameter_type
          FROM security.parameter_grammar
         WHERE is_active = TRUE AND language = 'id'
    """)).fetchall()
    return {r[0] for r in rows}


def _fetch_synonyms(conn) -> set[str]:
    rows = conn.execute(text("""
        SELECT phrase FROM security.intent_synonym
         WHERE is_active = TRUE
    """)).fetchall()
    return {r[0] for r in rows}


# ---------------------------------------------------------------
# [FIX-CROSS-SEED] filter_grammar union check
# ---------------------------------------------------------------
def _verify_filter_grammar(conn) -> tuple[int, int, list[tuple[str, str]]]:
    from scripts.db.seed_intent_registry import _FILTER_GRAMMAR_SEED
    from scripts.db.seed_filter_grammar  import SEED_ROWS

    expected_pairs: list[tuple[str, str]] = (
        [(r["filter_key"], r["pattern"]) for r in _FILTER_GRAMMAR_SEED]
        + [(r["filter_key"], r["pattern"]) for r in SEED_ROWS]
    )

    # Ekspektasi eksplisit: filter_key baru wajib ada minimal 1 baris
    # aktif (independen dari SEED_ROWS — mencegah regresi bila entry
    # di SEED_ROWS tidak sengaja terhapus).
    EXPECTED_NEW_FILTER_KEYS = {
        "q", "limit", "latest", "overdue_days",
        "validate", "stock", "missing",
    }

    missing: list[tuple[str, str]] = []
    for fk, pat in expected_pairs:
        row = conn.execute(text("""
            SELECT 1 FROM security.filter_grammar
             WHERE filter_key = :fk
               AND pattern    = :pat
               AND is_active  = TRUE
             LIMIT 1
        """), {"fk": fk, "pat": pat}).fetchone()
        if row is None:
            missing.append((fk, pat[:70]))

    for fk in sorted(EXPECTED_NEW_FILTER_KEYS):
        row = conn.execute(text("""
            SELECT 1 FROM security.filter_grammar
             WHERE filter_key = :fk AND is_active = TRUE
             LIMIT 1
        """), {"fk": fk}).fetchone()
        if row is None:
            missing.append((fk, "<no active row>"))

    return len(expected_pairs) - len(
        [m for m in missing if m[0] in {fk for fk, _ in expected_pairs}]
    ), len(expected_pairs), missing


# ---------------------------------------------------------------
# [FIX-BUG-DUE-TODAY] Wiring check end-to-end
# ---------------------------------------------------------------
def _verify_due_today_wiring(conn) -> list[str]:
    """Pastikan 'invoice_due_today' ter-wire dari parameter_grammar
    sampai intent_command.

    Checklist (dari SQL migration yang disertakan):
      1. parameter_grammar aktif untuk parameter_type='invoice_due_today'
      2. intent aktif untuk intent_key='invoice_due_today'
      3. intent_command aktif dengan handler_method='due_today'
      4. handler_method='due_today' ada di CHECK constraint
         (intent_command_handler_method_check)
    """
    problems: list[str] = []

    # 1. parameter_grammar
    if conn.execute(text("""
        SELECT 1 FROM security.parameter_grammar
         WHERE parameter_type = 'invoice_due_today' AND is_active = TRUE
         LIMIT 1
    """)).fetchone() is None:
        problems.append(
            "parameter_grammar: 'invoice_due_today' tidak aktif"
        )

    # 2. intent
    if conn.execute(text("""
        SELECT 1 FROM security.intent
         WHERE intent_key = 'invoice_due_today' AND is_active = TRUE
         LIMIT 1
    """)).fetchone() is None:
        problems.append(
            "intent: 'invoice_due_today' tidak aktif"
        )

    # 3. intent_command
    row = conn.execute(text("""
        SELECT handler_method, handler_class
          FROM security.intent_command
         WHERE intent_key = 'invoice_due_today' AND is_active = TRUE
    """)).fetchone()
    if row is None:
        problems.append("intent_command: 'invoice_due_today' tidak aktif")
    elif row[0] != "due_today":
        problems.append(
            f"intent_command: 'invoice_due_today' handler_method="
            f"{row[0]!r}, expected 'due_today'"
        )
    else:
        log.info(
            "  [OK] intent_command: invoice_due_today → %s.%s",
            row[1], row[0],
        )

    # 4. CHECK constraint memuat due_today
    row = conn.execute(text("""
        SELECT pg_get_constraintdef(c.oid)
          FROM pg_constraint c
          JOIN pg_class     t ON t.oid = c.conrelid
          JOIN pg_namespace n ON n.oid = t.relnamespace
         WHERE n.nspname = 'security'
           AND t.relname = 'intent_command'
           AND c.conname = 'intent_command_handler_method_check'
    """)).fetchone()
    if row is None:
        problems.append(
            "CHECK constraint intent_command_handler_method_check tidak ada"
        )
    elif "'due_today'" not in row[0]:
        problems.append(
            "CHECK constraint tidak memuat 'due_today'"
        )

    return problems


# ---------------------------------------------------------------
# [FIX-BUG-INVOICE-NAME] Functional test regex (bukan cek keberadaan)
# ---------------------------------------------------------------
def _verify_invoice_name_extraction(conn) -> list[str]:
    """Buktikan bahwa kombinasi pattern `nama_customer` di DB
    mengekstrak 'pak ovral' pada DUA input:

      a. "laporan invoice pak ovral"        (tanpa prefix)   → fallback
      b. "laporan invoice agen pak ovral"    (dengan prefix)  → registry

    Simulasi merge `find_filters`: pattern dengan PRIORITAS TERKECIL
    yang match menang (bukan last-match-wins). Baik a maupun b harus
    menghasilkan capture yang sama: 'pak ovral'.
    """
    problems: list[str] = []

    rows = conn.execute(text("""
        SELECT pattern, extract_group, priority
          FROM security.filter_grammar
         WHERE is_active = TRUE AND filter_key = 'nama_customer'
         ORDER BY priority ASC
    """)).fetchall()

    if not rows:
        problems.append("filter_grammar: tidak ada pattern nama_customer aktif")
        return problems

    def _simulate(text_input: str) -> tuple[str | None, int | None]:
        """Pattern dengan priority terkecil yang match menang."""
        for pat, grp, prio in rows:
            m = re.search(pat, text_input, re.IGNORECASE)
            if m:
                return (m.group(grp) or "").strip(), prio
        return None, None

    test_cases = [
        # (input, expected_capture, expected_priority_source)
        ("laporan invoice pak ovral",       "pak ovral", 60),
        ("laporan invoice agen pak ovral",  "pak ovral", 45),
    ]
    for text_input, expected_capture, expected_prio in test_cases:
        got, prio = _simulate(text_input)
        if got is None:
            problems.append(
                f"regex nama_customer tidak match {text_input!r}"
            )
            continue
        if got.lower() != expected_capture.lower():
            problems.append(
                f"regex nama_customer({prio}) capture {got!r} != "
                f"{expected_capture!r} untuk {text_input!r}"
            )
            continue
        if prio != expected_prio:
            problems.append(
                f"regex nama_customer match dari priority={prio}, "
                f"expected priority={expected_prio} untuk {text_input!r}"
            )
            continue
        log.info(
            "  [OK] %r → priority=%d capture=%r",
            text_input, prio, got,
        )

    return problems


# ---------------------------------------------------------------
# Checks
# ---------------------------------------------------------------
def _check_param_types(cat: str, expected: set[str],
                       present: set[str]) -> list[str]:
    missing = sorted(expected - present)
    if not missing:
        log.info("  [OK] %s — %d parameter_type cocok", cat, len(expected))
        return []
    for m in missing:
        log.error("  [FAIL] %s — parameter_type %r TIDAK ada", cat, m)
    return missing


def _check_synonyms(cat: str, expected: set[str],
                    present: set[str]) -> list[str]:
    missing = sorted(expected - present)
    if not missing:
        log.info("  [OK] %s — %d synonym cocok", cat, len(expected))
        return []
    for m in missing:
        log.error("  [FAIL] %s — phrase %r TIDAK ada", cat, m)
    return missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true",
                        help="exit!=0 bila ada FAIL.")
    args = parser.parse_args(argv)

    fails: list[str] = []

    with pg_engine.connect() as conn:
        pt_present  = _fetch_param_types(conn)
        syn_present = _fetch_synonyms(conn)
        ff_found, ff_total, ff_missing = _verify_filter_grammar(conn)

        log.info("=== PARAMETER_GRAMMAR ===")
        for cat, expected in EXPECTED_PARAM_TYPES.items():
            fails.extend(_check_param_types(cat, expected, pt_present))

        log.info("=== INTENT_SYNONYM ===")
        for cat, expected in EXPECTED_SYNONYMS.items():
            fails.extend(_check_synonyms(cat, expected, syn_present))

        log.info("=== WIRING: due_today end-to-end ===")
        wt = _verify_due_today_wiring(conn)
        if wt:
            for p in wt:
                log.error("  [FAIL] %s", p)
            fails.extend(wt)
        else:
            log.info("  [OK] invoice_due_today ter-wire: "
                     "parameter_grammar → intent → intent_command → CHECK")

        log.info("=== FILTER_FUNCTIONAL (Bug #2) ===")
        fn = _verify_invoice_name_extraction(conn)
        if fn:
            for p in fn:
                log.error("  [FAIL] %s", p)
            fails.extend(fn)

        log.info("=== FILTER_GRAMMAR (union kedua seed) ===")
        if ff_missing:
            log.error("  [FAIL] filter_grammar: %d/%d baris tidak ditemukan",
                      len(ff_missing), ff_total)
            for fk, pat in ff_missing:
                log.error("         missing: %-15s ← %s", fk, pat)
            fails.extend([f"filter_grammar:{fk}" for fk, _ in ff_missing])
        else:
            log.info("  [OK] filter_grammar: %d/%d baris aktif",
                     ff_found, ff_total)

    log.info("=== CATATAN ===")
    log.info("Skenario 01-R1..01-R16 & 02-R1..02-R15 memakai method "
             "spesifik (by_shift, dst) — BELUM di-seed.")

    if fails:
        log.error("TOTAL FAIL: %d", len(fails))
        return 1 if args.strict else 0
    log.info("SEMUA CHECK OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())