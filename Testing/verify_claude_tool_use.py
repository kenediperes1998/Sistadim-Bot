#!/usr/bin/env python3
"""Verifikasi refactor [A.1–A.10] Claude tool_use.

Jalankan:
    python -m scripts.verify_claude_tool_use
"""
from __future__ import annotations

import ast
import inspect
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _handle_source() -> str | None:
    src = ROOT / "src" / "whatsapp" / "command_handler.py"
    text = src.read_text(encoding="utf-8")
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if (isinstance(node, ast.FunctionDef) and node.name == "handle"
                and node.col_offset == 4):  # class method level
            return ast.get_source_segment(text, node)
    return None


def check_tool_count() -> tuple[bool, str]:
    """[A.4] TOOL_DEFINITIONS >= 20."""
    from src.ai.tools import TOOL_DEFINITIONS
    n = len(TOOL_DEFINITIONS)
    return n >= 20, f"TOOL_DEFINITIONS count = {n} (target >= 20)"


def check_names_unique() -> tuple[bool, str]:
    from src.ai.tools import TOOL_DEFINITIONS
    names = [t["name"] for t in TOOL_DEFINITIONS]
    if len(names) != len(set(names)):
        dups = [n for n in set(names) if names.count(n) > 1]
        return False, f"Duplikat: {dups}"
    return True, f"{len(names)} tool unik"


def check_whitelist_sync() -> tuple[bool, str]:
    """[A.9] setiap tool punya handler; tidak ada handler yatim."""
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
    return True, f"{len(declared)} tool = {len(registered)} handler"


def check_hooks_removed() -> tuple[bool, str]:
    """[A.2] 7 hardcoded hook tidak ada di handle()."""
    body = _handle_source()
    if body is None:
        return False, "handle() tidak ditemukan"
    patterns = [
        r'if\s+raw\s+and\s+["\']pembayaran["\']\s+in\s+raw\.lower\(\)',
        r'if\s+raw\s+and\s+["\']bayar["\']\s+in\s+raw\.lower\(\)',
        r'if\s+raw\s+and\s+["\']invoice["\']\s+in\s+raw\.lower\(\)',
        r'if\s+raw\s+and\s+["\']inv/["\']\s+in\s+raw\.lower\(\)',
        r'if\s+raw\s+and\s+["\']komisi["\']\s+in\s+raw\.lower\(\)',
        r'if\s+raw\s+and\s+["\']penagihan["\']\s+in\s+raw\.lower\(\)',
        r'if\s+raw\s+and\s+["\']tagihan["\']\s+in\s+raw\.lower\(\)',
        r'if\s+raw\s+and\s+["\']keterangan["\']\s+in\s+raw\.lower\(\)',
        r'if\s+raw\s+and\s+["\']produksi["\']\s+in\s+raw\.lower\(\)',
        r'if\s+raw\s+and\s+["\']pengiriman["\']\s+in\s+raw\.lower\(\)',
    ]
    found = [p for p in patterns if re.search(p, body)]
    if found:
        return False, f"{len(found)} hook masih ada"
    return True, "0 hook tersisa di handle()"


def check_no_dispatch_chat_scenario() -> tuple[bool, str]:
    """[A.3] _dispatch_chat_scenario tidak dipanggil dari handle()."""
    body = _handle_source() or ""
    if "_dispatch_chat_scenario" in body:
        return False, "_dispatch_chat_scenario masih dipanggil"
    return True, "_dispatch_chat_scenario tidak dipanggil"


def check_no_dispatch_report_command() -> tuple[bool, str]:
    """[A.3] _dispatch_report_command tidak dipanggil dari handle()."""
    body = _handle_source() or ""
    if "_dispatch_report_command" in body:
        return False, "_dispatch_report_command masih dipanggil"
    return True, "_dispatch_report_command tidak dipanggil"


def check_tool_use_entry() -> tuple[bool, str]:
    """[A.1] _try_claude_tool_use ada dan dipanggil dari handle()."""
    from src.whatsapp.command_handler import WhatsAppCommandHandler
    if not hasattr(WhatsAppCommandHandler, "_try_claude_tool_use"):
        return False, "method tidak ada"
    body = _handle_source() or ""
    if "_try_claude_tool_use" not in body:
        return False, "method ada tapi tidak dipanggil"
    return True, "method ada dan dipanggil"


def check_executor_signature() -> tuple[bool, str]:
    """[A.5] ToolExecutor.execute punya signature handler-context."""
    from src.ai.tool_executor import ToolExecutor
    init_params = list(
        inspect.signature(ToolExecutor.__init__).parameters.keys()
    )
    if "handler" not in init_params:
        return False, f"__init__ tidak punya handler: {init_params}"
    exec_params = list(
        inspect.signature(ToolExecutor.execute).parameters.keys()
    )
    missing = {"name", "sender", "user_id"} - set(exec_params)
    if missing:
        return False, f"execute kurang param: {missing}"
    return True, "signature OK"


def check_resolve_with_tools() -> tuple[bool, str]:
    """[A.6] resolve_with_tools tetap ada (backward compat)."""
    from src.ai.nlu.claude_nlu import ClaudeNLU
    if not hasattr(CLaudeNLU if False else ClaudeNLU, "resolve_with_tools"):
        return False, "resolve_with_tools tidak ada"
    return True, "resolve_with_tools OK"


def check_parameter_from_claude() -> tuple[bool, str]:
    """[A.7] parameter diambil dari tool args (Claude), bukan RuleIntentParser."""
    body = _handle_source() or ""
    if "_try_claude_tool_use" not in body:
        return False, "_try_claude_tool_use tidak dipanggil"
    from src.whatsapp.command_handler import WhatsAppCommandHandler
    fn = getattr(WhatsAppCommandHandler, "_try_claude_tool_use", None)
    if fn is None:
        return False, "method tidak ada"
    src = inspect.getsource(fn)
    if "args = dict(tu.get(\"input\")" not in src:
        return False, "args tidak diambil dari tool_use.input"
    if "RuleIntentParser" in src:
        return False, "masih pakai RuleIntentParser untuk parameter"
    return True, "parameter dari tool_use.input (Claude)"


def check_no_import_dynamic() -> tuple[bool, str]:
    """[A.9] tidak ada import dinamis dari nama tool."""
    from src.ai import tool_executor
    src = inspect.getsource(tool_executor)
    if "__import__(" in src and "_TOOL_HANDLERS" in src:
        # Cek apakah __import__ dipanggil dengan variabel tool
        if "import_module" in src or "getattr(" in src:
            return False, "ada import dinamis"
    return True, "whitelist literal (register_tool decorator)"


def main() -> int:
    checks = [
        ("[A.4] TOOL_DEFINITIONS >= 20", check_tool_count),
        ("Tool names unique", check_names_unique),
        ("[A.9] whitelist sinkron", check_whitelist_sync),
        ("[A.2] 7 hooks dihapus", check_hooks_removed),
        ("[A.3] _dispatch_chat_scenario tidak di handle()",
         check_no_dispatch_chat_scenario),
        ("[A.3] _dispatch_report_command tidak di handle()",
         check_no_dispatch_report_command),
        ("[A.1] _try_claude_tool_use dipanggil", check_tool_use_entry),
        ("[A.5] ToolExecutor signature", check_executor_signature),
        ("[A.6] resolve_with_tools ada", check_resolve_with_tools),
        ("[A.7] parameter dari Claude", check_parameter_from_claude),
        ("[A.9] no dynamic import", check_no_import_dynamic),
    ]
    failed = 0
    for label, fn in checks:
        try:
            ok, msg = fn()
        except Exception as exc:
            ok, msg = False, f"EXCEPTION: {exc}"
        print(f"{'✅' if ok else '❌'} {label}: {msg}")
        if not ok:
            failed += 1

    print()
    if failed:
        print(f"FAIL — {failed} check gagal")
        return 1
    print("PASS — semua check lulus")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())