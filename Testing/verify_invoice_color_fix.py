"""Verifikasi Request 01 — invoice color fix (Python, TANPA DB).

Jalankan dari root project:
    python -m Testing.verify_invoice_color_fix

Menguji:
    1. INVOICE_COLOR_MAP — note konsisten dengan company + bank_account.
    2. _COLOR_FILL_HEX   — satu entri per warna di INVOICE_COLOR_MAP.
    3. resolve_color()   — normalisasi + fallback (None/unknown → hijau).
    4. export_excel()    — header_fill & note mengikuti warna yang dipilih.
       (Service di-stub, tidak menyentuh PostgreSQL.)
"""
from __future__ import annotations

import io
import sys

from openpyxl import load_workbook

from src.reports.invoice_report import (
    INVOICE_COLOR_MAP,
    _COLOR_FILL_HEX,
    InvoiceReport,
)


def _hex_of_pattern(pat) -> str:
    """Ambil kode hex dari PatternFill openpyxl (mis. '00E0457B' → 'E0457B')."""
    argb = (pat.start_color.rgb or "") if pat else ""
    if len(argb) == 8 and argb.upper().startswith(("00", "FF")):
        return argb.upper()[-6:]
    return argb.upper()


def check_map_consistency() -> list[str]:
    """note WAJIB memuat company + bank_account milik warnanya sendiri."""
    errors: list[str] = []
    for key, entry in INVOICE_COLOR_MAP.items():
        note = entry["note"]
        if entry["bank_account"] not in note:
            errors.append(
                f"[{key}] note tidak memuat bank_account "
                f"{entry['bank_account']!r}: {note!r}"
            )
        if entry["company"] not in note:
            errors.append(
                f"[{key}] note tidak memuat company "
                f"{entry['company']!r}: {note!r}"
            )
    return errors


def check_fill_map_complete() -> list[str]:
    errors: list[str] = []
    for key in INVOICE_COLOR_MAP:
        if key not in _COLOR_FILL_HEX:
            errors.append(f"Warna {key!r} tidak ada di _COLOR_FILL_HEX.")
    return errors


def check_resolve_color() -> list[str]:
    errors: list[str] = []
    cases = [
        ("hijau", "hijau"), ("pink", "pink"), ("biru", "biru"),
        ("HIJAU", "hijau"), ("pink ", "pink"),
        (None, "hijau"), ("", "hijau"), ("unknown", "hijau"),
    ]
    for raw, expected in cases:
        got = InvoiceReport.resolve_color(raw)
        if got != expected:
            errors.append(
                f"resolve_color({raw!r}) → {got!r}, expected {expected!r}"
            )
    return errors


def check_export_fill() -> list[str]:
    """Panggil export_excel & periksa header_fill + note di xlsx hasil.

    Service di-stub supaya verifikasi tidak membutuhkan PostgreSQL.
    """
    errors: list[str] = []
    for color, expected_hex in _COLOR_FILL_HEX.items():
        report = InvoiceReport()
        # Stub service — tidak memanggil DB.
        report.service.list_sheets = lambda: ["__VERIFY__"]
        report.service.business_rows = lambda *a, **kw: []

        try:
            content = report.export_excel(
                sheet_name="__VERIFY__",
                only_unpaid=True,
                color=color,
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(
                f"export_excel(color={color!r}) gagal: {exc!r}"
            )
            continue

        wb = load_workbook(io.BytesIO(content))
        ws = wb.active

        actual_hex = _hex_of_pattern(ws["A1"].fill)
        if actual_hex != expected_hex:
            errors.append(
                f"export_excel(color={color!r}) header_fill="
                f"{actual_hex!r}, expected {expected_hex!r}"
            )

        note_cell = ws.cell(row=ws.max_row, column=1).value or ""
        expected_note = INVOICE_COLOR_MAP[color]["note"]
        if note_cell != expected_note:
            errors.append(
                f"export_excel(color={color!r}) note={note_cell!r}, "
                f"expected {expected_note!r}"
            )
    return errors


def main() -> int:
    print("=== VERIFIKASI REQUEST 01 — INVOICE COLOR FIX ===\n")
    checks = {
        "INVOICE_COLOR_MAP.note ↔ company + bank_account": check_map_consistency,
        "_COLOR_FILL_HEX coverage": check_fill_map_complete,
        "InvoiceReport.resolve_color()": check_resolve_color,
        "InvoiceReport.export_excel() fill + note (stubbed)": check_export_fill,
    }
    total_errors = 0
    for label, fn in checks.items():
        errors = fn()
        if errors:
            total_errors += len(errors)
            print(f"[FAIL] {label}")
            for err in errors:
                print(f"       • {err}")
        else:
            print(f"[OK  ] {label}")

    print()
    if total_errors:
        print(f"❌ {total_errors} error ditemukan.")
        return 1
    print("✅ Semua pengecekan LULUS.")
    return 0


if __name__ == "__main__":
    sys.exit(main())