#!/usr/bin/env python3
"""Verifikasi Request 01 — jalur dispatch untuk contoh:
    "Saya mau pesan tau update invoice jatuh tempo."

Klarifikasi desain (dari kode aktual, bukan asumsi):
  - `due_soon` adalah PERIOD TYPE, di-exclude dari `_dispatch_chat_scenario`
    (lihat blok PERIOD-TYPE-EXCLUSION di `command_handler.py`).
  - Handler sebenarnya untuk `due_soon` = `InvoiceReport.try_handle_chat`,
    yang memanggil `list_due("due_soon")` → format compact.

Verifikasi membuktikan 4 hal:
  1. Pattern DB cocok setelah normalisasi tanda baca (patch §4 aktif).
  2. `_dispatch_chat_scenario` mengembalikan None (by design untuk period
     type) — bukan tanda bug.
  3. `try_handle_chat` menangkap input dan menghasilkan compact_pagination
     (jalur yang benar untuk period type).
  4. Kombinasi output = pembuka dinamis + compact list (dari
     `_with_opening` di `handle()`).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.services.intent_registry import get_registry


_INPUT_RAW = "Saya mau pesan tau update invoice jatuh tempo."


def test_parameter_with_clean() -> None:
    clean = " ".join(re.sub(r"[^\w\s]", " ", _INPUT_RAW.lower()).split())
    got = get_registry().get_parameter(clean)
    assert got == ("invoice jatuh tempo", "due_soon"), got
    print(f"[OK] get_parameter(clean) = {got}")


def test_command_exists_for_due_soon() -> None:
    spec = get_registry().get_command("due_soon")
    assert spec is not None, "CommandSpec('due_soon') tidak ada di DB"
    assert spec.handler_class.endswith(":InvoiceReport"), spec.handler_class
    assert spec.handler_method == "due_soon", spec.handler_method
    print(
        f"[OK] get_command('due_soon') → "
        f"{spec.handler_class}::{spec.handler_method}"
    )

def test_dispatch_chat_scenario_returns_none_for_period_type() -> None:
    from src.whatsapp.command_handler import WhatsAppCommandHandler
    h = WhatsAppCommandHandler.__new__(WhatsAppCommandHandler)
    h._authorize = lambda *a, **k: None
    result = WhatsAppCommandHandler._dispatch_chat_scenario(
        h, _INPUT_RAW, sender="dummy-sender", user_id="dummy-user",
    )
    assert result is None, (
        f"_dispatch_chat_scenario unexpectedly returned {result!r}. "
        f"Design: `due_soon` adalah period type, WAJIB di-exclude dari "
        f"scenario dispatch (lihat blok PERIOD-TYPE-EXCLUSION di "
        f"command_handler.py). Handler sebenarnya = try_handle_chat."
    )
    print(
        "[OK] _dispatch_chat_scenario returned None "
        "(by design: due_soon = period type)"
    )

def test_try_handle_chat_handles_input() -> None:
    """BUKTI JALUR: `try_handle_chat` menangani period type `due_soon`."""
    from src.reports.invoice_report import InvoiceReport

    class _StubService:
        def list_sheets(self):
            return []

        def business_rows(self, *a, **k):
            return []

    report = InvoiceReport(service=_StubService())
    result = report.try_handle_chat(_INPUT_RAW)
    assert result is not None, (
        "try_handle_chat tidak menangkap input. Cek regex "
        "_CHAT_DUE_* di invoice_report.py."
    )
    assert isinstance(result, dict), type(result)
    assert "message" in result or "compact_pagination" in result, (
        f"Hasil try_handle_chat tidak berisi message/compact_pagination: "
        f"keys={list(result)}"
    )
    print(
        f"[OK] try_handle_chat routed; keys={list(result)[:6]}"
    )

def test_with_opening_prepends_dynamic_text() -> None:
    from src.whatsapp.command_handler import WhatsAppCommandHandler
    h = WhatsAppCommandHandler.__new__(WhatsAppCommandHandler)
    h._nlg_generator = None
    wrapped = WhatsAppCommandHandler._with_opening(
        h,
        {"message": "BODY"},
        _INPUT_RAW,
    )
    assert wrapped.get("_opening_applied") is True, (
        "sentinel tidak di-set — patch _with_opening belum aktif"
    )
    assert wrapped["message"].startswith("Baik, berikut adalah"), (
        f"pembuka dinamis tidak muncul: {wrapped['message'][:80]!r}"
    )
    assert "BODY" in wrapped["message"]
    print(
        f"[OK] _with_opening prepended; "
        f"message_prefix={wrapped['message'][:55]!r}"
    )


if __name__ == "__main__":
    test_parameter_with_clean()
    test_command_exists_for_due_soon()
    test_dispatch_chat_scenario_returns_none_for_period_type()
    test_try_handle_chat_handles_input()
    test_with_opening_prepends_dynamic_text()
    print(
        "\nVerifikasi Request 01 LULUS — alur aktual (period type via "
        "try_handle_chat + pembuka dinamis) terkonfirmasi."
    )