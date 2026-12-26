#!/usr/bin/env python3
"""Perbaiki indentasi `command_handler.py` yang rusak karena paste patch.

Cara kerja:
  - Parse AST berulang kali.
  - Selama muncul `IndentationError: expected an indented block after '<x>'
    statement on line N`, cari baris non-blank terakhir sebelum baris
    error; jika berakhiran ':' → re-indent baris error menjadi (indent
    baris ':' + 4).
  - Berhenti ketika AST valid atau tidak ada pola yang bisa difix.

Read-only terhadap baris lain. Tidak menambah/menghapus statement.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

PATH = Path("src/whatsapp/command_handler.py")


def try_fix(text: str) -> tuple[str, list[str]]:
    logs: list[str] = []
    for _ in range(50):
        try:
            ast.parse(text)
            return text, logs
        except IndentationError as exc:
            lines = text.splitlines()
            err_idx = exc.lineno - 1          # 0-based, baris yang salah
            if err_idx < 0 or err_idx >= len(lines):
                raise
            curr = lines[err_idx]
            curr_indent = len(curr) - len(curr.lstrip())
            # Cari baris non-blank sebelumnya.
            prev_idx = err_idx - 1
            while prev_idx >= 0 and not lines[prev_idx].strip():
                prev_idx -= 1
            if prev_idx < 0:
                raise
            prev = lines[prev_idx].rstrip()
            if not prev.endswith(":"):
                raise
            prev_indent = len(prev) - len(prev.lstrip())
            expected = prev_indent + 4
            if curr_indent >= expected:
                raise
            lines[err_idx] = " " * expected + curr.lstrip()
            logs.append(
                f"Baris {exc.lineno}: indent {curr_indent} -> {expected} "
                f"({curr.lstrip()[:60]!r})"
            )
            text = "\n".join(lines) + "\n"
    raise RuntimeError("Tidak selesai dalam 50 iterasi.")


if __name__ == "__main__":
    src = PATH.read_text(encoding="utf-8")
    try:
        new_src, logs = try_fix(src)
    except IndentationError as exc:
        bad = src.splitlines()[exc.lineno - 1] if exc.lineno else "?"
        print(f"GAGAL auto-fix: {exc}")
        print(f"  Line {exc.lineno}: {bad!r}")
        sys.exit(1)
    except Exception as exc:
        print(f"GAGAL: {exc}")
        sys.exit(1)

    if not logs:
        print("File sudah valid — tidak ada yang diperbaiki.")
        sys.exit(0)

    for ln in logs:
        print(ln)
    PATH.write_text(new_src, encoding="utf-8")
    print(f"Selesai: {len(logs)} baris diperbaiki.")