#!/usr/bin/env python3
# /home/nitesane98/Documents/Sistadim-ERP/scripts/verify_genai_chatbot.py
"""Verifikasi GenAI chatbot — Claude-first, DB-driven dispatch.

Memastikan codebase berjalan dalam mode Generative AI, bukan rules-based.

Checks:
  A. CLAUDE_API_KEY dikonfigurasi di settings.
  B. claude_primary_nlu_enabled & claude_assistant_enabled = True.
  C. TOOL_DEFINITIONS ≥ 20 dengan nama unik.
  D. tool_executor._TOOL_HANDLERS == TOOL_DEFINITIONS (whitelist sinkron).
  E. Hardcoded `_report_map` tidak ada di command_handler.py.
  F. DB dispatch (`_registry.get_command`) hadir.
  G. `_dispatch_report_command` (dead code) sudah dihapus.
  H. Claude & NLU pipeline dipanggil SEBELUM `_resolve_rule_intent`.

Run:
    python -m scripts.verify_genai_chatbot
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check_api_key() -> tuple[bool, str]:
    try:
        from src.config.settings import settings
        key = str(getattr(settings, "claude_api_key", "") or "").strip()
        if not key:
            return False, "CLAUDE_API_KEY kosong — GenAI tidak aktif."
        return True, f"CLAUDE_API_KEY len={len(key)} (prefix={key[:7]}...)."
    except Exception as exc:
        return False, f"settings load gagal: {exc}"


def check_settings_flags() -> tuple[bool, str]:
    try:
        from src.config.settings import settings
        checks = {}
        for name in ("claude_primary_nlu_enabled", "claude_assistant_enabled"):
            checks[name] = bool(getattr(settings, name, False))
        ok = all(checks.values())
        return ok, ", ".join(f"{k}={v}" for k, v in checks.items())
    except Exception as exc:
        return False, f"settings: {exc}"


def check_tool_definitions() -> tuple[bool, str]:
    try:
        from src.ai.tools import TOOL_DEFINITIONS
        n = len(TOOL_DEFINITIONS)
        names = [t.get("name") for t in TOOL_DEFINITIONS]
        if n < 20:
            return False, f"Hanya {n} tool (<20)."
        if len(names) != len(set(names)):
            return False, "Nama tool duplikat."
        return True, f"{n} tool, nama unik."
    except Exception as exc:
        return False, f"import: {exc}"


def check_tool_executor_whitelist() -> tuple[bool, str]:
    try:
        from src.ai.tools import TOOL_DEFINITIONS
        from src.ai import tool_executor
        declared = {t["name"] for t in TOOL_DEFINITIONS}
        registered = set(tool_executor._TOOL_HANDLERS.keys())
        missing = declared - registered
        extra = registered - declared
        if missing:
            return False, f"Tool tanpa handler: {sorted(missing)}"
        if extra:
            return False, f"Handler tanpa tool: {sorted(extra)}"
        return True, f"{len(declared)} tool = {len(registered)} handler."
    except Exception as exc:
        return False, f"tool_executor: {exc}"


def _read_handler_source() -> str:
    src = ROOT / "src" / "whatsapp" / "command_handler.py"
    return src.read_text(encoding="utf-8")


def check_no_report_map() -> tuple[bool, str]:
    text = _read_handler_source()
    if "_report_map: dict" in text:
        return False, "_report_map hardcoded masih ada (rules-based)."
    return True, "_report_map dihapus (DB-driven)."


def check_db_dispatch() -> tuple[bool, str]:
    text = _read_handler_source()
    if "_registry.get_command(normalized)" not in text:
        return False, "Tidak ada `_registry.get_command(normalized)`."
    return True, "DB dispatch present."


def check_no_dead_dispatcher() -> tuple[bool, str]:
    text = _read_handler_source()
    if "def _dispatch_report_command" in text:
        return False, "_dispatch_report_command masih ada (dead code)."
    return True, "_dispatch_report_command dihapus."


def check_claude_first_order() -> tuple[bool, str]:
    text = _read_handler_source()
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc}"

    handle_src = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "handle":
            handle_src = ast.get_source_segment(text, node) or ""
            break
    if not handle_src:
        return False, "handle() tidak ditemukan."

    pos_claude = handle_src.find("_try_claude_tool_use")
    pos_nlu = handle_src.find("_get_nlu_pipeline")
    pos_rule = handle_src.find("_resolve_rule_intent")

    if pos_claude < 0 or pos_nlu < 0 or pos_rule < 0:
        return False, (
            f"posisi tidak ditemukan: claude={pos_claude}, "
            f"nlu={pos_nlu}, rule={pos_rule}"
        )

    if pos_claude < pos_rule and pos_nlu < pos_rule:
        return True, (
            f"Claude(pos={pos_claude}) & NLU(pos={pos_nlu}) "
            f"mendahului rule(pos={pos_rule})."
        )
    return False, (
        f"Rule resolver (pos={pos_rule}) mendahului Claude/NLU. "
        f"claude={pos_claude}, nlu={pos_nlu}"
    )


def main() -> int:
    checks = [
        ("CLAUDE_API_KEY",                check_api_key),
        ("GenAI settings flags",          check_settings_flags),
        ("TOOL_DEFINITIONS",              check_tool_definitions),
        ("Tool executor whitelist",       check_tool_executor_whitelist),
        ("No hardcoded _report_map",      check_no_report_map),
        ("DB dispatch present",           check_db_dispatch),
        ("Dead code removed",             check_no_dead_dispatcher),
        ("Claude-first order",            check_claude_first_order),
    ]
    failed = 0
    for label, fn in checks:
        try:
            ok, msg = fn()
        except Exception as exc:
            ok, msg = False, f"EXCEPTION: {exc}"
        print(f"{'OK  ' if ok else 'FAIL'}  {label:32s}: {msg}")
        if not ok:
            failed += 1

    print()
    if failed:
        print(f"FAIL — {failed}/{len(checks)} checks failed.")
        return 1
    print(f"PASS — {len(checks)}/{len(checks)} checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())