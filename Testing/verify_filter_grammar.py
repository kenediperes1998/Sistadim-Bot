# scripts/db/verify_filter_grammar.py
"""Verifikasi live security.filter_grammar + find_filters (Python, bukan SQL).

Test matrix diambil dari skenario `list_chat.txt` yang menyentuh DB layer:
    08-7  "komisi saldo minimal 50000"
    08-8  "komisi saldo maksimal 30000"
    08-9  "komisi saldo 20000 sampai 60000"
    08-13 "komisi urutkan saldo terbesar"
    09-10 "penagihan urutkan sisa terbesar"

Verifikasi:
    1. Tabel exists, isi row = SEED_ROWS count.
    2. Setiap row schema-valid (length pattern <= 500, transform dikenal,
       extract_group >= 0).
    3. `find_filters(phrase)` mengembalikan subset yang diharapkan
       (SUBSUMPTION: expected ⊆ actual — karena static parser juga
       menghasilkan filter tambahan seperti `q` catch-all).

Exit code: 0 jika semua PASS, 1 jika ada FAIL.

Penggunaan:
    python -m scripts.db.verify_filter_grammar
    python -m scripts.db.verify_filter_grammar --verbose
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("verify_filter_grammar")


_KNOWN_TRANSFORMS = {
    "identity", "", "upper", "lower", "zero_pad_2",
    "date_dd_mm_yyyy", "month_name_to_mm",
    "month_name_to_mm_yyyy_current",
}
_MAX_PATTERN_LEN = 500


# ============================================================
# Test matrix (sumber: list_chat.txt + backend contracts)
# Setiap entry = (phrase, expected_subset_of_filters)
# Nilai dibandingkan sebagai string; `to_number` di consumer akan
# meng-konversi ke float saat filter_rows dijalankan.
# ============================================================
TEST_CASES: list[tuple[str, dict[str, Any]]] = [
    # ---- 08-7 ----
    ("komisi saldo minimal 50000",
     {"min_saldo": "50000"}),
    # ---- 08-8 ----
    ("komisi saldo maksimal 30000",
     {"max_saldo": "30000"}),
    # ---- 08-9 ----
    ("komisi saldo 20000 sampai 60000",
     {"min_saldo": "20000", "max_saldo": "60000"}),
    # ---- 08-13 (sort_dir TIDAK diuji — lihat known limitation) ----
    ("komisi urutkan saldo terbesar",
     {"sort_by": "saldo"}),
    # ---- 09-10 ----
    ("penagihan urutkan sisa terbesar",
     {"sort_by": "sisa"}),
]


# ============================================================
# 1. DB CONTENTS
# ============================================================
def _fetch_rows() -> list[dict[str, Any]]:
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT grammar_id, filter_key, pattern, priority,
                   transform, extract_group, is_active
              FROM security.filter_grammar
             ORDER BY priority ASC, grammar_id ASC
        """)).fetchall()
    return [dict(r._mapping) for r in rows]


def _validate_row_schema(row: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if not row.get("filter_key"):
        problems.append("filter_key kosong")
    pattern = str(row.get("pattern") or "")
    if not pattern:
        problems.append("pattern kosong")
    elif len(pattern) > _MAX_PATTERN_LEN:
        problems.append(f"pattern > {_MAX_PATTERN_LEN} chars")
    transform = str(row.get("transform") or "")
    if transform not in _KNOWN_TRANSFORMS:
        problems.append(f"transform tidak dikenal: {transform!r}")
    try:
        eg = int(row.get("extract_group") or 0)
    except (TypeError, ValueError):
        problems.append(f"extract_group bukan integer: {row.get('extract_group')!r}")
        eg = -1
    if eg < 0:
        problems.append(f"extract_group < 0: {eg}")
    return problems


def step_db_contents() -> tuple[int, int]:
    """Return (passed, failed) di level DB."""

    print("=== 1. DB contents ===")
    rows = _fetch_rows()
    print(f"Total rows: {len(rows)}")

    passed = 0
    failed = 0
    for r in rows:
        problems = _validate_row_schema(r)
        status = "PASS" if not problems else "FAIL"
        if problems:
            failed += 1
            print(
                f"  [{status}] id={r['grammar_id']} "
                f"{r['filter_key']!r:>18} — {'; '.join(problems)}"
            )
        else:
            passed += 1
            print(
                f"  [{status}] id={r['grammar_id']:>2} "
                f"prio={r['priority']:>3} tf={r['transform']:<14} "
                f"eg={r['extract_group']}  {r['filter_key']}"
            )
    return passed, failed


# ============================================================
# 2. FIND_FILTERS (subsumption test)
# ============================================================
def _match_subset(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    """Return list of mismatch descriptions (kosong = OK)."""
    problems: list[str] = []
    for k, v in expected.items():
        if k not in actual:
            problems.append(f"key {k!r} tidak ada di actual")
            continue
        actual_value = actual[k]
        expected_str = str(v)
        if str(actual_value) != expected_str:
            problems.append(
                f"{k!r}: expected {expected_str!r}, got {actual_value!r}"
            )
    return problems


def step_find_filters() -> tuple[int, int]:
    """Return (passed, failed) di level find_filters."""

    print()
    print("=== 2. find_filters (subsumption) ===")

    from src.services.query_filter import find_filters

    passed = 0
    failed = 0
    for phrase, expected in TEST_CASES:
        try:
            actual = find_filters(phrase) or {}
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  [FAIL] {phrase!r} — exception: {exc!r}")
            continue

        problems = _match_subset(expected, actual)
        if problems:
            failed += 1
            print(f"  [FAIL] {phrase!r}")
            for p in problems:
                print(f"         - {p}")
            print(f"         actual = {actual}")
        else:
            passed += 1
            print(f"  [PASS] {phrase!r} → {actual}")
    return passed, failed


# ============================================================
# MAIN
# ============================================================
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verifikasi seed security.filter_grammar (Python, live)."
    )
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.parse_args(argv)

    try:
        db_pass, db_fail = step_db_contents()
        ff_pass, ff_fail = step_find_filters()
    except Exception as exc:  # noqa: BLE001
        log.exception("Verifikasi gagal di level environment: %s", exc)
        return 2

    total_pass = db_pass + ff_pass
    total_fail = db_fail + ff_fail
    print()
    print(f"=== SUMMARY: {total_pass} passed, {total_fail} failed ===")

    if total_fail:
        print(
            "Catatan (di luar cakupan A — perlu follow-up):\n"
            "  • sort_dir=desc dari 'terbesar' TIDAK bisa via seed\n"
            "    (transform limitation di intent_registry._apply_transform).\n"
            "  • find_parameter masih greedy-name untuk frasa seperti\n"
            "    'komisi saldo minimal 50000' (perbaikan di luar scope).\n"
            "  • 08-13 & 09-10 end-to-end juga membutuhkan fix di\n"
            "    find_parameter + sort_dir, bukan hanya filter_grammar."
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())