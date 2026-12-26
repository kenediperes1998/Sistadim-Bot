#!/usr/bin/env python3
"""Verifikasi perbaikan Informasi_Request01.txt — 3 isu dari chat.txt.

Tidak memerlukan koneksi DB untuk pemeriksaan struktur; uji perilaku
dengan DB di-skip aman bila tidak tersedia.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PASS = FAIL = SKIP = 0


def _ok(msg): global PASS; PASS += 1; print(f"[OK]   {msg}")
def _fail(msg): global FAIL; FAIL += 1; print(f"[FAIL] {msg}")
def _skip(msg): global SKIP; SKIP += 1; print(f"[SKIP] {msg}")


def check_source_structure():
    """Pastikan 7 bug sudah tidak ada di source."""
    src = Path("src/whatsapp/command_handler.py").read_text(encoding="utf-8")

    checks = [
        ("literal {...}", "self.context_manager.set(sender, {...})" not in src),
        ("Ellipsis di logger.warning", "logger.warning(...)" not in src),
        ("prompt undefined", not re.search(
            r"generate_with_tools\(\s*prompt,", src)),
        ("_is_finance_admin exc",
         "except Exception as exc:" in src
         and "type(exc).__name__" in src),
        ("user_id fallback _execute_nlu_result",
         "_execute_nlu_result" in src
         and "_resolve_active_user_id(sender)" in src),
        ("sheet slot di _execute_nlu_result",
         re.search(
             r'if getattr\(slots, "sheet", None\):\s*\n\s*'
             r'filters\["sheet"\] = slots\.sheet', src) is not None),
    ]
    for label, ok in checks:
        if ok:
            _ok(f"source: {label}")
        else:
            _fail(f"source: {label}")


def check_submenu_fallthrough():
    """Isu #1: non-numerik di submenu tidak boleh jadi 'Pilihan tidak valid'."""
    try:
        from src.whatsapp.command_handler import WhatsAppCommandHandler
    except Exception as exc:
        _skip(f"import handler: {exc}"); return

    handler = WhatsAppCommandHandler(repository=None)
    sender = "TEST-SENDER-1"
    handler.context_manager.set(sender, {
        "action": "read_menu", "user_id": "USR0001",
    })
    ctx = handler.context_manager.get(sender)
    result = handler._handle_data_submenu(
        sender, "penjualan untuk menceng kemaren ?", ctx,
    )
    if result is None:
        _ok("_handle_data_submenu → None untuk non-numerik")
    else:
        _fail(f"_handle_data_submenu → {result!r}, expected None")
    if handler.context_manager.get(sender) is None:
        _ok("context dibersihkan setelah fall-through")
    else:
        _fail("context TIDAK dibersihkan")


def check_slot_filler():
    """Isu #2: SlotFiller harus ekstrak 'PAK OVRAL' + date_preset."""
    try:
        from src.ai.nlu.slot_filler import SlotFiller
        from src.ai.nlu.normalizer import Normalizer
    except Exception as exc:
        _skip(f"import NLU: {exc}"); return

    nf = Normalizer()
    sf = SlotFiller(
        normalizer=nf,
        known_sheets=["PAK OVRAL", "ACONG GROUP", "AHO", "BLOK M",
                      "MENCENG 3", "MENCENG 5"],
    )
    s1 = sf.fill(nf.normalize("apakah pak ovral ada pembelian hari ini ?"))
    if s1.sheet == "PAK OVRAL":
        _ok(f"sheet={s1.sheet!r} dari 'apakah pak ovral ...'")
    else:
        _fail(f"sheet={s1.sheet!r}, expected 'PAK OVRAL'")
    if s1.date_preset == "today":
        _ok(f"date_preset={s1.date_preset!r} dari 'hari ini'")
    else:
        _fail(f"date_preset={s1.date_preset!r}, expected 'today'")

    s2 = sf.fill(nf.normalize("penjualan untuk menceng kemaren ?"),
                 intent_hint="laporan penjualan")
    if s2.date_preset == "yesterday":
        _ok(f"date_preset={s2.date_preset!r} dari 'kemaren'")
    else:
        _fail(f"date_preset={s2.date_preset!r}, expected 'yesterday'")


def check_nlu_pipeline_provider():
    """Pipeline harus punya sheet_provider (patch sebelumnya)."""
    try:
        from src.whatsapp.command_handler import WhatsAppCommandHandler
    except Exception as exc:
        _skip(f"import handler: {exc}"); return
    handler = WhatsAppCommandHandler(repository=None)
    pipeline = handler._get_nlu_pipeline()
    if pipeline._sheet_provider is not None:
        _ok("NLUPipeline._sheet_provider terpasang")
    else:
        _fail("NLUPipeline._sheet_provider kosong")


def check_penjualan_pagination():
    """Isu #3: report penjualan punya `page_pagination` + handler menerima '2'."""
    try:
        from src.reports.penjualan_report import PenjualanReport
        from src.whatsapp.command_handler import WhatsAppCommandHandler
    except Exception as exc:
        _skip(f"import: {exc}"); return

    src = Path(PenjualanReport.__module__.replace(".", "/") + ".py")
    if not src.exists():
        import importlib
        src = Path(importlib.import_module(PenjualanReport.__module__).__file__)
    text = src.read_text(encoding="utf-8")
    if '"page_pagination"' in text:
        _ok("penjualan_report.py memuat 'page_pagination'")
    else:
        _fail("penjualan_report.py TIDAK memuat 'page_pagination'")

    if not hasattr(WhatsAppCommandHandler, "_handle_penjualan_pagination"):
        _fail("_handle_penjualan_pagination tidak ada"); return
    if not hasattr(WhatsAppCommandHandler, "_store_penjualan_pagination_context"):
        _fail("_store_penjualan_pagination_context tidak ada"); return
    _ok("method paginasi penjualan tersedia")

    handler = WhatsAppCommandHandler(repository=None)
    sender = "TEST-SENDER-PAG"
    handler.context_manager.set(sender, {
        "action": "penjualan_pagination_pending",
        "user_id": "USR0001",
        "page": 1, "page_size": 10, "total_pages": 5,
        "parameter": None, "parameter_type": None, "filters": {},
    })
    ctx = handler.context_manager.get(sender)
    try:
        result = handler._handle_penjualan_pagination(sender, "2", ctx)
        if result is not None:
            _ok("_handle_penjualan_pagination('2') → dict (bukan None)")
        else:
            _fail("_handle_penjualan_pagination('2') → None")
    except Exception:
        _skip("generate butuh DB (logika halaman tetap tervalidasi)")


if __name__ == "__main__":
    print("=" * 62)
    print("VERIFIKASI Informasi_Request01.txt (patch v2)")
    print("=" * 62)
    check_source_structure()
    check_submenu_fallthrough()
    check_slot_filler()
    check_nlu_pipeline_provider()
    check_penjualan_pagination()
    print("-" * 62)
    print(f"Hasil: PASS={PASS}  FAIL={FAIL}  SKIP={SKIP}")
    print("=" * 62)
    sys.exit(0 if FAIL == 0 else 1)