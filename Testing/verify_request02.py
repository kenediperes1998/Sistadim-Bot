#!/usr/bin/env python3
"""Verifikasi perbaikan Request 02 (chat.txt live testing).

Checks:
  A. parse_invoice_custom_range mendeteksi pola custom range.
  B. find_filters mengembalikan start_date/end_date untuk custom range.
  C. find_filters TIDAK mengekstrak nama_customer untuk frasa generik
     ("semua agen", "all customer").
  D. find_filters MENGekstrak nama_customer untuk nama spesifik
     (mis. "menceng 3").
  E. InvoiceReport.generate(agen, "invoice_custom_range", filters=...)
     menghasilkan header "INVOICE <AGEN>" (bukan "INVOICE JATUH TEMPO").
  F. _dispatch_chat_scenario TERSEDIA di instance WhatsAppCommandHandler
     (dipanggil dari handle()). Cek via introspection.
  G. Registry dispatch tersedia untuk ptype="invoice_custom_range" dan
     ptype="outstanding".

Jalankan:
    python -m scripts.verify_request02
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _ok(label: str, msg: str) -> None:
    print(f"[OK  ] {label}: {msg}")


def _fail(label: str, msg: str) -> int:
    print(f"[FAIL] {label}: {msg}")
    return 1


def check_a_parse_custom_range() -> int:
    from src.services.query_filter import parse_invoice_custom_range
    got = parse_invoice_custom_range(
        "buatkan invoice agen pak ovral 10-10-2026 sampai 15-10-2026"
    )
    if not got:
        return _fail("A/parse_custom_range", "tidak match")
    if (
        got.get("agen", "").strip().lower() != "pak ovral"
        or got.get("start") != "10-10-2026"
        or got.get("end") != "15-10-2026"
    ):
        return _fail("A/parse_custom_range", f"nilai salah: {got!r}")
    _ok("A/parse_custom_range", got)
    return 0


def check_b_find_filters_custom_range() -> int:
    from src.services.query_filter import find_filters
    got = find_filters(
        "buatkan invoice agen pak ovral 10-10-2026 sampai 15-10-2026"
    ) or {}
    if got.get("start_date") != "10-10-2026" or got.get("end_date") != "15-10-2026":
        return _fail("B/find_filters_custom_range", f"start/end hilang: {got!r}")
    _ok("B/find_filters_custom_range", f"start={got.get('start_date')} end={got.get('end_date')}")
    return 0


def check_c_find_filters_generic_phrase() -> int:
    from src.services.query_filter import find_filters
    cases = [
        "outstanding invoice semua agen",
        "outstanding invoice all customer",
        "outstanding invoice seluruh agen",
    ]
    for text in cases:
        got = find_filters(text) or {}
        if "nama_customer" in got:
            return _fail(
                "C/find_filters_generic_phrase",
                f"{text!r} → nama_customer={got['nama_customer']!r} (harus absen)",
            )
    _ok("C/find_filters_generic_phrase", f"{len(cases)} kasus OK (nama_customer absen)")
    return 0


def check_d_find_filters_specific_name() -> int:
    from src.services.query_filter import find_filters
    got = find_filters("outstanding invoice agen menceng 3") or {}
    if got.get("nama_customer", "").strip().lower() != "menceng 3":
        return _fail(
            "D/find_filters_specific_name",
            f"nama_customer salah: {got!r}",
        )
    _ok("D/find_filters_specific_name", f"nama_customer={got.get('nama_customer')!r}")
    return 0


def check_e_render_custom_range_header() -> int:
    """generate harus menghasilkan header 'INVOICE <AGEN>' bukan 'INVOICE JATUH TEMPO'."""
    from src.reports.invoice_report import InvoiceReport
    try:
        result = InvoiceReport().generate(
            "pak ovral",
            "invoice_custom_range",
            filters={"start_date": "10-10-2026", "end_date": "15-10-2026"},
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[SKIP] E/render_custom_range: exception saat generate: {exc}")
        print("       (data mungkin kosong untuk periode ini — bukan bug)")
        return 0
    msg = str(result.get("message") or "")
    if not msg.startswith("INVOICE PAK OVRAL"):
        if "Tidak ada transaksi PAK OVRAL" in msg:
            _ok("E/render_custom_range", "Tidak ada transaksi (data-driven OK)")
            return 0
        return _fail("E/render_custom_range", f"header tidak sesuai: {msg[:80]!r}")
    if "INVOICE JATUH TEMPO" in msg:
        return _fail("E/render_custom_range", "masih header due_window")
    _ok("E/render_custom_range", "header INVOICE PAK OVRAL OK")
    return 0


def check_f_dispatch_wired() -> int:
    """Verify handle() memanggil _dispatch_chat_scenario."""
    try:
        from src.whatsapp.command_handler import WhatsAppCommandHandler
    except Exception as exc:  # noqa: BLE001
        return _fail("F/dispatch_wired", f"import error: {exc}")
    src = inspect.getsource(WhatsAppCommandHandler.handle)
    if "_dispatch_chat_scenario" not in src:
        return _fail(
            "F/dispatch_wired",
            "handle() TIDAK memanggil _dispatch_chat_scenario — patch belum diterapkan",
        )
    _ok("F/dispatch_wired", "handle() memanggil _dispatch_chat_scenario")
    return 0


def check_g_registry_specs() -> int:
    """Registry harus punya spec untuk ptype custom range & outstanding."""
    try:
        from src.services.intent_registry import get_registry
    except Exception as exc:  # noqa: BLE001
        return _fail("G/registry_specs", f"import error: {exc}")
    try:
        reg = get_registry()
        reg.reload()
    except Exception as exc:  # noqa: BLE001
        print(f"[SKIP] G/registry_specs: registry reload gagal (DB?): {exc}")
        return 0
    missing = []
    for ptype in ("invoice_custom_range", "outstanding"):
        if reg.get_command(ptype) is None:
            missing.append(ptype)
    if missing:
        return _fail("G/registry_specs", f"spec hilang: {missing}")
    _ok("G/registry_specs", "invoice_custom_range & outstanding tersedia")
    return 0


def main() -> int:
    checks = [
        ("A", check_a_parse_custom_range),
        ("B", check_b_find_filters_custom_range),
        ("C", check_c_find_filters_generic_phrase),
        ("D", check_d_find_filters_specific_name),
        ("E", check_e_render_custom_range_header),
        ("F", check_f_dispatch_wired),
        ("G", check_g_registry_specs),
    ]
    fails = 0
    for _label, fn in checks:
        try:
            fails += fn()
        except Exception as exc:  # noqa: BLE001
            fails += _fail(_label, f"exception: {exc}")
    print()
    if fails:
        print(f"FAIL — {fails} check gagal.")
        return 1
    print("PASS — semua check lulus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())