#!/usr/bin/env python3
"""Terapkan 7 patch Informasi_Request01 pada command_handler.py.

Idempotent: setiap patch didahului pengecekan 'sudah ada' → skip bila
sudah. Menolak berjalan bila pattern 'before' tidak ditemukan (deteksi
file berubah manual / versi berbeda).
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

PATH = Path("src/whatsapp/command_handler.py")

# (kode, label, before, after)
PATCHES: list[tuple[str, str, str, str]] = [
    (
        "A", "_is_finance_admin: except as exc",
        '''        except Exception:

            logger.warning(
                "_is_finance_admin gagal user=%s: %s",
                user_id, type(exc).__name__,
            )''',
        '''        except Exception as exc:
            logger.warning(
                "_is_finance_admin gagal user=%s: %s",
                user_id, type(exc).__name__,
            )''',
    ),
    (
        "B", "_try_claude_tool_use: prompt → raw",
        '''        try:
            response = client.generate_with_tools(
                prompt, TOOL_DEFINITIONS,
                system=system_prompt, max_tokens=2048,
            )''',
        '''        try:
            response = client.generate_with_tools(
                raw, TOOL_DEFINITIONS,
                system=system_prompt, max_tokens=2048,
            )''',
    ),
    (
        "C", "_try_claude_tool_use: logger.warning Ellipsis",
        '''        if final_result is None:
            return None
        if final_result.get("status") == "UNKNOWN_TOOL":
            logger.warning(...)
            return None''',
        '''        if final_result is None:
            return None
        if final_result.get("status") == "UNKNOWN_TOOL":
            logger.warning(
                "[A.1] Tool %r tidak ada di whitelist tool_executor; "
                "fallback ke pipeline normal.", name,
            )
            return None''',
    ),
    (
        "D", "_execute_nlu_result: user_id fallback to session",
        '''        normalized = intent.lower()
        user_id = getattr(command, "user_id", None) or sender
        slots = getattr(result, "slots", None)''',
        '''        normalized = intent.lower()
        user_id = (
            getattr(command, "user_id", None)
            or self._resolve_active_user_id(sender)
            or sender
        )
        slots = getattr(result, "slots", None)''',
    ),
    (
        "E", "_execute_nlu_result: sheet slot → filters",
        '''        filters: dict[str, Any] = {}
        if slots is not None:
            if getattr(slots, "date_preset", None):
                filters.setdefault("date_preset", slots.date_preset)
            if getattr(slots, "shift", None):
                filters["shift"] = slots.shift''',
        '''        filters: dict[str, Any] = {}
        if slots is not None:
            if getattr(slots, "date_preset", None):
                filters.setdefault("date_preset", slots.date_preset)
            if getattr(slots, "sheet", None):
                filters["sheet"] = slots.sheet
                filters.setdefault("nama_customer", slots.sheet)
            if getattr(slots, "shift", None):
                filters["shift"] = slots.shift''',
    ),
    (
        "F", "_execute_nlu_result: piutang compact context literal",
        '''                if (
                    normalized == "laporan piutang"
                    and isinstance(_db_result, dict)
                    and _db_result.get("compact_list")
                ):
                    self.context_manager.set(sender, {...})''',
        '''                if (
                    normalized == "laporan piutang"
                    and isinstance(_db_result, dict)
                    and _db_result.get("compact_list")
                ):
                    self.context_manager.set(sender, {
                        "action": "piutang_compact_pending",
                        "user_id": user_id,
                        "compact_list": _db_result["compact_list"],
                    })''',
    ),
    (
        "G", "_execute_rule_intent: user_id fallback to session",
        '''        user_id = getattr(command, "user_id", None) or sender
        pc = SimpleNamespace(''',
        '''        user_id = (
            getattr(command, "user_id", None)
            or self._resolve_active_user_id(sender)
            or sender
        )
        pc = SimpleNamespace(''',
    ),
]


def apply_patches(src: str) -> tuple[str, list[str]]:
    logs: list[str] = []
    for code, label, before, after in PATCHES:
        if after in src:
            logs.append(f"[{code}] SKIP (sudah terpasang): {label}")
            continue
        if before not in src:
            raise RuntimeError(
                f"[{code}] Pattern TIDAK ditemukan: {label}\n"
                f"  before[:200]={before[:200]!r}"
            )
        src = src.replace(before, after, 1)
        logs.append(f"[{code}] APPLIED: {label}")
    return src, logs


if __name__ == "__main__":
    src = PATH.read_text(encoding="utf-8")
    try:
        new_src, logs = apply_patches(src)
    except RuntimeError as exc:
        print(f"GAGAL: {exc}", file=sys.stderr)
        sys.exit(1)

    if new_src == src:
        print("Tidak ada perubahan (semua patch sudah terpasang).")
        sys.exit(0)

    try:
        ast.parse(new_src)
    except SyntaxError as exc:
        print(f"VALIDASI GAGAL: {exc}", file=sys.stderr)
        sys.exit(1)

    PATH.write_text(new_src, encoding="utf-8")
    for line in logs:
        print(line)
    applied = sum(1 for x in logs if "APPLIED" in x)
    print(f"Selesai. {applied} patch diterapkan.")