"""Verifikasi B.3 — LLM-first parameter + tool selection.

Read-only, tanpa DB. Jalankan:
    python -m scripts.verify_request01_b3_tools
"""
from __future__ import annotations
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _c(label, cond, detail=""):
    print(f"[{'OK  ' if cond else 'FAIL'}] {label}"
          + (f" — {detail}" if detail else ""))
    return cond


def verify_report_params_enum() -> bool:
    from src.ai.tools import _REPORT_PARAMS
    enum = _REPORT_PARAMS["properties"]["parameter_type"]["enum"]
    required = {
        "this_week", "last_week",
        "this_month", "last_month",
        "this_year", "last_year",
    }
    missing = required - set(enum)
    return _c(
        f"_REPORT_PARAMS.parameter_type punya preset lengkap",
        not missing, f"missing={missing}" if missing else "",
    )


def verify_filters_schema_description() -> bool:
    from src.ai.tools import _FILTERS_SCHEMA
    desc = _FILTERS_SCHEMA.get("description", "")
    required_tokens = (
        "date_preset", "min_total_invoice", "max_total_invoice",
        "start_date", "end_date",
    )
    missing = [t for t in required_tokens if t not in desc]
    return _c(
        "_FILTERS_SCHEMA.description memuat filter penting",
        not missing, f"missing={missing}" if missing else "",
    )


def verify_laporan_invoice_tool() -> bool:
    from src.ai.tools import TOOL_DEFINITIONS
    names = {t["name"] for t in TOOL_DEFINITIONS}
    ok = _c("tool 'laporan_invoice' terdaftar",
            "laporan_invoice" in names)

    from src.ai import tool_executor as tx
    handlers = getattr(tx, "_TOOL_HANDLERS", {})
    ok &= _c("handler 'laporan_invoice' terdaftar di _TOOL_HANDLERS",
             "laporan_invoice" in handlers)
    return ok


def verify_resolve_period_preset_via_ptype() -> bool:
    from datetime import date
    from src.services import query_filter as qf

    today = date(2026, 11, 10)  # data-driven: 10-11-2026
    for preset in (
        "this_week", "last_week",
        "this_month", "last_month",
        "this_year", "last_year",
    ):
        p = qf.resolve_period(None, preset, {}, today=today)
        if not p.is_bounded:
            return _c(
                f"resolve_period(None, '{preset}') bounded",
                False, f"got kind={p.kind} start={p.start} end={p.end}",
            )
    _c("resolve_period handles preset via parameter_type", True)
    return True

def verify_e2e_this_month() -> bool:
    """Verifikasi perilaku AKTUAL _preset_range('this_month').

    Data-driven (bukan asumsi): _preset_range di query_filter.py
    mendefinisikan:
        this_month → (today.replace(day=1), today)
    yaitu [awal bulan, HARI INI] — BUKAN akhir bulan.
    Perilaku ini juga konsisten untuk filters["date_preset"]="this_month".
    """
    from datetime import date
    from src.services import query_filter as qf

    today = date(2026, 11, 10)
    p = qf.resolve_period(None, "this_month", {}, today=today)
    ok = _c("this_month start=01-11-2026",
            p.start == date(2026, 11, 1), f"got {p.start}")
    ok &= _c("this_month end=today (10-11-2026)",
             p.end == today, f"got {p.end}")
    # Idempotensi dengan jalur filters["date_preset"]:
    p2 = qf.resolve_period(None, None, {"date_preset": "this_month"}, today=today)
    ok &= _c("date_preset='this_month' identik",
             (p2.start, p2.end) == (p.start, p.end),
             f"got {p2.start}..{p2.end}")
    return ok


def main() -> int:
    print("=" * 62)
    print("VERIFIKASI B.3 — LLM-FIRST PARAMETERS")
    print("=" * 62)
    checks = [
        ("enum _REPORT_PARAMS",         verify_report_params_enum()),
        ("filters schema desc",         verify_filters_schema_description()),
        ("tool laporan_invoice",        verify_laporan_invoice_tool()),
        ("resolve_period preset",       verify_resolve_period_preset_via_ptype()),
        ("this_month range",            verify_e2e_this_month()),
    ]
    print("\n" + "=" * 62)
    failed = [n for n, ok in checks if not ok]
    if failed:
        print(f"FAILED: {failed}")
        return 1
    print("SEMUA VERIFIKASI B.3 LULUS.")
    return 0


if __name__ == "__main__":
    sys.exit(main())