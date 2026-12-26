"""Verifikasi P1–P4 — data-driven, tidak mengarang angka.

Jalankan:  python -m scripts.audit_response_output
Exit 0 = semua OK, 1 = ada FAIL.
"""
from __future__ import annotations
import sys


def _check(label: str, cond: bool, detail: str = "") -> bool:
    mark = "OK  " if cond else "FAIL"
    print(f"[{mark}] {label}" + (f" — {detail}" if detail else ""))
    return cond


def verify_B4_parse_nominal() -> bool:
    from src.ui.response_format import format_idr, _parse_nominal

    # [CORRECTED] Sub-rupiah DIPOTONG (truncate), bukan dibulatkan.
    # IDR tidak memakai sub-rupiah dalam praktik; truncation adalah
    # perilaku yang benar untuk display.
    cases = [
        ("Rp. 8.000.000",     8_000_000),
        ("Rp8.000.000",       8_000_000),
        ("rp8.000.000",       8_000_000),
        ("Rp 8.000.000,50",   8_000_000),   # truncate .50
        ("-Rp8.000.000",     -8_000_000),
        ("-Rp. 8.000.000",   -8_000_000),
        ("8000000",           8_000_000),
        ("0",                 0),
        ("",                  0),
        ("abc",               0),
    ]
    ok = True
    for raw, expected in cases:
        got = _parse_nominal(raw)
        ok &= _check(
            f"_parse_nominal({raw!r})", got == expected,
            f"got={got} expected={expected}",
        )
    for raw in ("Rp. 8.000.000", "Rp8.000.000", "-Rp. 8.000.000"):
        formatted = format_idr(_parse_nominal(raw))
        reparsed = _parse_nominal(formatted)
        ok &= _check(
            f"format_idr round-trip {raw!r}",
            reparsed == _parse_nominal(raw),
            f"formatted={formatted!r} reparsed={reparsed}",
        )
    return ok


def verify_B3_wizard_numeric() -> bool:
    """Reproduksi B3 tanpa memanggil wizard (yang butuh handler).

    Wizards melakukan guard `if not value: return error` SEBELUM
    memanggil `to_number`. Jadi `""` bukan wizard-parse case.
    Test ini memastikan `to_number` membedakan non-numerik (None)
    dari numerik.
    """
    from src.services import query_filter as qf

    non_numeric = ["abc", "xy", "???", "nol"]
    numeric = ["-1", "0", "500000", "Rp 500.000", "1.500.000"]

    ok = True
    for raw in non_numeric:
        got = qf.to_number(raw)
        ok &= _check(
            f"to_number({raw!r}) is None",
            got is None,
            f"got={got!r}",
        )
    for raw in numeric:
        got = qf.to_number(raw)
        ok &= _check(
            f"to_number({raw!r}) is not None",
            got is not None,
            f"got={got!r}",
        )
    return ok


def verify_B1_recursion_fixed() -> bool:
    import inspect
    from src.whatsapp.command_handler import WhatsAppCommandHandler

    src = inspect.getsource(WhatsAppCommandHandler._execute_rule_intent)
    has_short_circuit = 'entity == "invoice"' in src
    has_direct_dispatch = "self.invoice_report.generate" in src
    return _check(
        "P1 short-circuit invoice entity",
        has_short_circuit and has_direct_dispatch,
        "",
    )


def verify_B2_raw_text_preserved() -> bool:
    import inspect
    from src.whatsapp.command_handler import WhatsAppCommandHandler

    src = inspect.getsource(WhatsAppCommandHandler._execute_rule_intent)
    idx = src.find('if action in {"REPORT", "DAILY_REPORT"} and entity:')
    if idx < 0:
        return _check("P1 cabang REPORT ditemukan", False)
    block = src[idx: idx + 800]
    has_raw_assign = "pc.raw_text = raw" in block
    has_cmd_assign = "pc.raw_text = pc.command" in block
    return _check(
        "P1 raw_text dipertahankan (pc.raw_text = raw)",
        has_raw_assign and not has_cmd_assign,
        "",
    )


def verify_wizard_files_numeric() -> bool:
    import pathlib
    files = [
        "src/whatsapp/wizards/penjualan.py",
        "src/whatsapp/wizards/pembayaran.py",
        "src/whatsapp/wizards/produksi.py",
        "src/whatsapp/wizards/cctv_validasi.py",
        "src/whatsapp/wizards/komisi_pencairan.py",
    ]
    ok = True
    for f in files:
        p = pathlib.Path(f)
        text = p.read_text(encoding="utf-8")
        ok &= _check(f"{f} memakai to_number", "qf.to_number(" in text, "")
    return ok


def main() -> int:
    checks = [
        ("B4 _parse_nominal",            verify_B4_parse_nominal()),
        ("B3 wizard numeric",            verify_B3_wizard_numeric()),
        ("B1 recursion short-circuit",   verify_B1_recursion_fixed()),
        ("B2 raw_text preserved",        verify_B2_raw_text_preserved()),
        ("B3 wizard files",              verify_wizard_files_numeric()),
    ]
    print()
    print("=" * 60)
    failed = [n for n, ok in checks if not ok]
    if failed:
        print(f"FAILED: {failed}")
        return 1
    print("SEMUA VERIFIKASI LULUS.")
    return 0


if __name__ == "__main__":
    sys.exit(main())