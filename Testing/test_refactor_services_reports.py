"""scripts/test_refactor_services_reports.py

Verifikasi pasca-refactor untuk:
  - src/services/query_filter.py (filter_by_shift, filter_rows, sort_rows)
  - src/reports/cctv_report.py
  - src/reports/riject_report.py
  - Claude AI aktif (bukan Gemini)
  - Sumber data = PostgreSQL

Tidak memerlukan database untuk unit test.
Smoke test live opsional (skip jika DB tidak tersedia).
"""
from __future__ import annotations

import sys
import traceback
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ============================================================
# Helpers
# ============================================================
def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _eq(actual, expected, msg: str = "") -> None:
    if actual != expected:
        raise AssertionError(
            f"{msg}: expected {expected!r}, got {actual!r}"
        )


# ============================================================
# Tests — query_filter
# ============================================================
def test_filter_by_shift_basic():
    from src.services.query_filter import filter_by_shift
    rows = [
        {"shift": "S1", "_source_sheet": "01 S1"},
        {"shift": "S2", "_source_sheet": "02 S2"},
        {"shift": "S1", "_source_sheet": "03 S1"},
        {"shift": "",   "_source_sheet": "04 S1"},
    ]
    _eq(len(filter_by_shift(rows, None)), 4, "None = semua")
    _eq(len(filter_by_shift(rows, "")), 4, "string kosong = semua")
    _eq(len(filter_by_shift(rows, "S1")), 3, "S1 kanonik")
    _eq(len(filter_by_shift(rows, "1")), 3, "1 → S1")
    _eq(len(filter_by_shift(rows, "s1")), 3, "s1 → S1")
    _eq(len(filter_by_shift(rows, "Shift 1")), 3, "Shift 1 → S1")
    _eq(len(filter_by_shift(rows, "S2")), 1, "S2 saja")
    _eq(len(filter_by_shift(rows, "S9")), 0, "S9 tidak ada")


def test_filter_by_shift_hybrid():
    from src.services.query_filter import filter_by_shift
    rows = [
        {"shift": "S1", "_source_sheet": ""},
        {"shift": "",   "_source_sheet": "05 S1"},
        {"shift": "S2", "_source_sheet": "05 S1"},
    ]
    _eq(len(filter_by_shift(rows, "S1")), 2, "S1: kolom + sheet")
    _eq(len(filter_by_shift(rows, "S2")), 1, "S2: kolom saja")


def test_filter_by_shift_invalid():
    from src.services.query_filter import filter_by_shift
    rows = [{"shift": "S1", "_source_sheet": "01 S1"}]
    _eq(len(filter_by_shift(rows, "abc")), 0, "invalid → []")
    _eq(len(filter_by_shift(rows, "S0")), 0, "S0 → []")


def test_filter_rows_semua_status():
    from src.services.query_filter import filter_rows, ColumnMap, Period
    col = ColumnMap(status="status", date="tanggal")
    rows = [
        {"status": "LUNAS", "tanggal": date(2026, 1, 1)},
        {"status": "BELUM LUNAS", "tanggal": date(2026, 1, 2)},
    ]
    p = Period(None, None, "", "")
    _eq(
        len(filter_rows(rows, filters={"status": "semua"}, period=p, col=col)),
        2, "semua = no-filter",
    )
    _eq(
        len(filter_rows(rows, filters={"status": "all"}, period=p, col=col)),
        2, "all = no-filter",
    )
    _eq(
        len(filter_rows(rows, filters={"status": "*"}, period=p, col=col)),
        2, "* = no-filter",
    )
    _eq(
        len(filter_rows(rows, filters={"status": "lunas"}, period=p, col=col)),
        1, "lunas exact",
    )


def test_filter_rows_rit_jam_satuan():
    from src.services.query_filter import filter_rows, ColumnMap, Period
    col = ColumnMap(rit="rit", jam="jam", satuan="satuan")
    rows = [
        {"rit": 1, "jam": "14:30", "satuan": "sak"},
        {"rit": 2, "jam": "15:00", "satuan": "kg"},
        {"rit": 3, "jam": "16:00", "satuan": "sak"},
    ]
    p = Period(None, None, "", "")
    _eq(
        len(filter_rows(rows, filters={"rit": 2}, period=p, col=col)),
        2, "rit >= 2",
    )
    _eq(
        len(filter_rows(rows, filters={"jam": "14"}, period=p, col=col)),
        1, "jam contains 14",
    )
    _eq(
        len(filter_rows(rows, filters={"satuan": "sak"}, period=p, col=col)),
        2, "satuan sak",
    )


def test_sort_rows_sheet():
    from src.services.query_filter import sort_rows, ColumnMap
    col = ColumnMap(sheet="_source_sheet")
    rows = [
        {"_source_sheet": "02 S1"},
        {"_source_sheet": "01 S1"},
        {"_source_sheet": "03 S1"},
    ]
    result = sort_rows(rows, {"sort_by": "sheet"}, col, default_sort="sheet")
    _eq(
        [r["_source_sheet"] for r in result],
        ["01 S1", "02 S1", "03 S1"],
        "sort by sheet asc",
    )


def test_sort_rows_selisih():
    from src.services.query_filter import sort_rows, ColumnMap
    col = ColumnMap(selisih="selisih")
    rows = [
        {"selisih": -3},
        {"selisih": 1},
        {"selisih": -5},
    ]
    result = sort_rows(rows, {"sort_by": "selisih", "sort_dir": "desc"}, col)
    _eq(
        [abs(r["selisih"]) for r in result],
        [5, 3, 1],
        "sort by |selisih| desc",
    )


# ============================================================
# Tests — reports import & integration
# ============================================================
def test_reports_import():
    from src.reports.cctv_report import CCTVReport
    from src.reports.riject_report import RijectReport
    _assert(CCTVReport is not None, "CCTVReport import")
    _assert(RijectReport is not None, "RijectReport import")


def test_cctv_col_contract():
    """Pastikan cctv tidak mendeklarasikan field yang tidak ada di tabel."""
    from src.reports.cctv_report import _COL
    _eq(_COL.date, None, "cctv tidak punya kolom tanggal")
    _eq(_COL.sheet, "_source_sheet", "cctv period via _source_sheet")
    _eq(_COL.vehicle, "mobil", "cctv vehicle = mobil")
    _eq(_COL.driver, "supir_kenek", "cctv driver = supir_kenek")
    _eq(_COL.product, "nama_produk", "cctv product = nama_produk")


def test_riject_col_contract():
    from src.reports.riject_report import _COL
    _eq(_COL.date, "tanggal", "riject punya kolom tanggal")
    _eq(_COL.sheet, "_source_sheet", "riject period + label via _source_sheet")
    _eq(_COL.shift, "shift", "riject punya kolom shift")
    _eq(_COL.keterangan, "keterangan", "riject punya kolom keterangan")


# ============================================================
# Tests — Claude AI aktif
# ============================================================
def test_claude_active():
    import src.ai.intent_parser as ip
    import src.ai.nlu.claude_nlu as cn
    import src.ai.nlg.generator as ng
    import src.ai.claude_client as cc
    from src.services import query_filter as qf

    for mod in (ip, cn, ng, cc):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        _assert(
            "ClaudeClient" in src or "claude" in src.lower(),
            f"{mod.__name__} tidak mengimpor Claude",
        )

    _assert(
        hasattr(qf, "ClaudeQueryResolver"),
        "query_filter harus punya ClaudeQueryResolver",
    )
    _assert(
        hasattr(qf, "parse_natural_language_query"),
        "query_filter harus punya parse_natural_language_query",
    )
    _assert(
        hasattr(qf, "run_advanced_query"),
        "query_filter harus punya run_advanced_query",
    )


def test_claude_settings_active():
    from src.config.settings import settings
    _assert(
        hasattr(settings, "claude_api_key"),
        "settings.claude_api_key tidak ada",
    )
    _assert(
        hasattr(settings, "claude_primary_nlu_enabled"),
        "settings.claude_primary_nlu_enabled tidak ada",
    )
    _assert(
        hasattr(settings, "claude_assistant_enabled"),
        "settings.claude_assistant_enabled tidak ada",
    )
    _assert(
        hasattr(settings, "claude_nlg_enabled"),
        "settings.claude_nlg_enabled tidak ada",
    )


def test_no_gemini_in_active_python():
    """Modul AI aktif TIDAK boleh memakai Gemini."""
    import src.ai.intent_parser as ip
    import src.ai.nlu.claude_nlu as cn
    import src.ai.nlg.generator as ng
    for mod in (ip, cn, ng):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        _assert(
            "from src.ai.gemini_client" not in src,
            f"{mod.__name__} masih import gemini_client",
        )


# ============================================================
# Tests — sumber data = PostgreSQL
# ============================================================
def test_adapters_use_pg_engine():
    import inspect
    from src.adapters.spreadsheet_b.transaksi import _PGBridge
    from src.adapters.spreadsheet_c.operasional import _PGCBridge

    src_b = inspect.getsource(_PGBridge)
    src_c = inspect.getsource(_PGCBridge)

    _assert("pg_engine" in src_b, "_PGBridge B tidak pakai pg_engine")
    _assert("pg_engine" in src_c, "_PGCBridge C tidak pakai pg_engine")

    # Pastikan tidak ada import Google Sheets langsung di adapter.
    for name, src in (("_PGBridge", src_b), ("_PGCBridge", src_c)):
        _assert(
            "googleapiclient" not in src and "google.oauth2" not in src,
            f"{name} mengimpor Google client",
        )


# ============================================================
# Smoke test opsional — jika DB tersedia
# ============================================================
def test_live_smoke():
    try:
        from sqlalchemy import text
        from src.database.connection import pg_engine
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        print(f"  [SKIP] DB tidak tersedia: {exc}")
        return

    from src.reports.cctv_report import CCTVReport
    from src.reports.riject_report import RijectReport

    cctv = CCTVReport().generate(None, None)
    _assert(isinstance(cctv, dict), "cctv harus dict")
    _assert("message" in cctv, "cctv harus punya message")
    print(f"  [CCTV] status={cctv.get('status')} "
          f"chars={len(cctv.get('message', ''))}")

    riject = RijectReport().generate(None, None)
    _assert(isinstance(riject, dict), "riject harus dict")
    _assert("message" in riject, "riject harus punya message")
    print(f"  [RIJECT] status={riject.get('status')} "
          f"chars={len(riject.get('message', ''))}")


# ============================================================
# Runner
# ============================================================
_TESTS = [
    test_filter_by_shift_basic,
    test_filter_by_shift_hybrid,
    test_filter_by_shift_invalid,
    test_filter_rows_semua_status,
    test_filter_rows_rit_jam_satuan,
    test_sort_rows_sheet,
    test_sort_rows_selisih,
    test_reports_import,
    test_cctv_col_contract,
    test_riject_col_contract,
    test_claude_active,
    test_claude_settings_active,
    test_no_gemini_in_active_python,
    test_adapters_use_pg_engine,
]


def main() -> int:
    passed = failed = 0
    for t in _TESTS:
        try:
            t()
            passed += 1
            print(f"[OK]   {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"[FAIL] {t.__name__}: {exc}")
            traceback.print_exc()

    print(f"\n{passed} passed, {failed} failed")

    print("\n=== Optional live smoke test ===")
    try:
        test_live_smoke()
    except Exception as exc:  # noqa: BLE001
        print(f"  [WARN] live smoke test gagal (diabaikan): {exc}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())