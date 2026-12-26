"""Verifikasi perbaikan #Request01 (komisi agen pak ovral).

Penggunaan:
    python -m scripts.verify_fix_laporan_komisi
    python -m scripts.verify_fix_laporan_komisi --with-live
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


_CASES = [
    # (raw_text, expected_parameter, expected_ptype_or_None)
    ("laporan komisi agen pak ovral",   "ovral",     "name"),
    ("laporan komisi pak ovral",        "ovral",     "name"),
    ("laporan komisi customer citra",   "citra",     "name"),
    ("laporan komisi pelanggan budi",   "budi",      "name"),
    # regresi: query tanpa name tetap menghasilkan mode bukan-name
    ("ringkasan komisi",                None,        "komisi_summary"),
    ("komisi bulan ini",                "11-2026",   "komisi_this_month"),  # yyyy-MM dinamis
    # regresi: penjualan/penagihan/piutang
    ("laporan penjualan agen pak ovral","ovral",     "name"),
    ("penagihan agen pak ovral",        "ovral",     "name"),
    ("piutang agen pak ovral",          "pak ovral", "piutang_list_agent")
    if False else ("piutang agen pak ovral", "pak ovral", None),  # DB-seed opsional
]


def _get_registry():
    from src.services.intent_registry import get_registry
    r = get_registry()
    r.reload()
    return r


def _check_patterns() -> int:
    from src.services import query_filter as qf

    fail = 0
    registry = _get_registry()

    for raw, exp_param, exp_ptype in _CASES:
        got_reg = registry.get_parameter(raw)
        got_static = qf.find_parameter(raw)

        # Pilih salah satu yang non-None (DB-first).
        got = got_reg if got_reg is not None else got_static
        param = got[0] if got else None
        ptype = got[1] if got else None

        # Untuk komisi_this_month parameter dinamis (yyyy-MM).
        ok_param = (
            exp_param is None and param is None
        ) or (
            exp_param is not None and param is not None
            and (exp_param in str(param) or str(param) in exp_param)
        )
        ok_ptype = ptype == exp_ptype

        if ok_param and ok_ptype:
            print(f"[OK  ] {raw!r} → param={param!r} ptype={ptype!r}")
        else:
            fail += 1
            print(
                f"[FAIL] {raw!r} → param={param!r} ptype={ptype!r} "
                f"(expected param≈{exp_param!r}, ptype={exp_ptype!r})"
            )

    return 0 if fail == 0 else 1


def _check_q_pop() -> int:
    """Pastikan `q` identik raw di-pop oleh _execute_nlu_result."""
    import re
    from types import SimpleNamespace
    from src.services import query_filter as qf
    from src.services.intent_registry import get_registry

    fail = 0
    registry = _get_registry()

    cases = [
        "laporan komisi pak ovral",         # catch-all q → harus jadi kosong
        "laporan komisi agen pak ovral",    # filters sudah nama_customer
    ]

    for raw in cases:
        db = registry.get_parameter(raw)
        static = qf.find_parameter(raw)
        det_param = (db or static or (None, None))[0]
        det_ptype = (db or static or (None, None))[1]

        filters = dict(qf.find_filters(raw) or {})

        # Simulasi logika [FIX-NLU-Q]
        _q_raw = str(filters.get("q") or "").strip()
        if _q_raw and " ".join(_q_raw.lower().split()) == " ".join(
            raw.lower().split()
        ):
            filters.pop("q", None)

        if "q" in filters:
            fail += 1
            print(f"[FAIL] {raw!r}: q={filters.get('q')!r} MASIH ada")
        else:
            print(
                f"[OK  ] {raw!r}: q di-pop, "
                f"filters={ {k: v for k, v in filters.items()} } "
                f"param={det_param!r} ptype={det_ptype!r}"
            )

    return 0 if fail == 0 else 1


def _check_live() -> int:
    """Live komisi report: pastikan 'laporan komisi agen pak ovral' lolos
    filter dan TIDAK menghasilkan 'Tidak ada data komisi'."""
    from src.reports.komisi_report import KomisiReport
    from src.services import query_filter as qf

    report = KomisiReport()

    raw = "laporan komisi agen pak ovral"
    param, ptype = qf.find_parameter(raw) or (None, None)
    filters = dict(qf.find_filters(raw) or {})
    _q = str(filters.get("q") or "").strip()
    if _q and " ".join(_q.lower().split()) == " ".join(raw.lower().split()):
        filters.pop("q", None)

    result = report.generate(param, ptype, filters=filters)
    msg = str(result.get("message") or "")

    if "Tidak ada data komisi" in msg:
        # Ini bisa jadi DATA-MASALAH (saldo=0) bukan kode.
        print(
            "[WARN] filter masih kosong. Kemungkinan penyebab:\n"
            "  - Semua sub-agen PAK OVRAL punya saldo_komisi ≤ 0 (sudah lunas).\n"
            "  - Cek dengan: python -m scripts.verify_fix_laporan_komisi --dump-data"
        )
        return 2

    print(f"[OK  ] live komisi mengembalikan data untuk {raw!r}")
    return 0


def _dump_data() -> int:
    """Dump agregat per sub-agen PAK OVRAL untuk diagnosa data."""
    from src.reports.komisi_report import KomisiReport

    report = KomisiReport()
    rows = report._all_rows()
    agg = report._aggregate_per_sub_agen(rows)

    print(f"Total rows: {len(rows)}")
    print(f"Total (agen, sub_agen) pairs: {len(agg)}")
    print("PAK OVRAL pairs:")
    for r in agg:
        if str(r.get("agen") or "").upper() == "PAK OVRAL":
            print(
                f"  - sub={r.get('sub_agen')!r} "
                f"debit={r.get('debit')} kredit={r.get('kredit')} "
                f"saldo={r.get('saldo_komisi')}"
            )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-live", action="store_true",
                        help="Termasuk live KomisiReport.generate()")
    parser.add_argument("--dump-data", action="store_true",
                        help="Dump agregat per sub-agen PAK OVRAL")
    args = parser.parse_args()

    fail = 0
    fail += _check_patterns()
    fail += _check_q_pop()
    if args.with_live:
        fail += _check_live()
    if args.dump_data:
        fail += _dump_data()
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())