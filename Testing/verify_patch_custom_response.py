#!/usr/bin/env python3
"""Verifikasi patch: custom response & generative bot.

Checks:
  1. BUG-1 Fix: _gi loop terdefinisi di IntentRegistry.get_parameter()
  2. FIX-2: _try_claude_rephrase memotong di batas kata (bukan return None)
  3. FIX-3: assistant_reply membaca claude_assistant_reply_max_chars dari settings
  4. Syntax check kedua file yang dimodifikasi
  5. NLG unit tests (5 test) tetap pass

Run:
    python Testing/verify_patch_custom_response.py
"""
from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ============================================================
# Check helpers
# ============================================================
def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def check_bug1_gi_loop() -> tuple[bool, str]:
    """BUG-1: for _gi in range(...) harus ada sebelum m.group(_gi)."""
    src = _read("src/services/intent_registry.py")
    lines = src.splitlines()
    gi_loop_found = False
    gi_used_found = False
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if "for _gi in range(" in s:
            gi_loop_found = True
        if "m.group(_gi)" in s:
            gi_used_found = True

    if not gi_loop_found:
        return False, "Loop 'for _gi in range(...)' tidak ditemukan — bug belum diperbaiki."
    if not gi_used_found:
        return False, "m.group(_gi) tidak ditemukan — kode berubah tak terduga."

    # Pastikan loop MENDAHULUI penggunaan _gi
    idx_loop = next(
        (i for i, l in enumerate(lines) if "for _gi in range(" in l), None
    )
    idx_use = next(
        (i for i, l in enumerate(lines) if "m.group(_gi)" in l), None
    )
    if idx_loop is None or idx_use is None:
        return False, "Tidak dapat menemukan posisi baris."
    if idx_loop >= idx_use:
        return False, (
            f"Loop (L{idx_loop+1}) bukan sebelum penggunaan (L{idx_use+1})."
        )
    return True, (
        f"Loop _gi (L{idx_loop+1}) mendahului m.group(_gi) (L{idx_use+1})."
    )


def check_fix2_rephrase_truncate() -> tuple[bool, str]:
    """FIX-2: _try_claude_rephrase harus rsplit (bukan return None) saat >200."""
    src = _read("src/ai/nlg/generator.py")
    # Pastikan pattern lama (return None bila >200) TIDAK ada di method _try_claude_rephrase
    lines = src.splitlines()
    in_method = False
    rephrase_bad_found = False
    fix_found = False
    for i, line in enumerate(lines, 1):
        if "def _try_claude_rephrase" in line:
            in_method = True
        if in_method:
            if 'return None' in line and i > 390 and i < 420:
                # Cek apakah konteks sebelumnya adalah "if len(text) > 200:"
                prev_lines = lines[max(0, i-3):i]
                if any("len(text) > 200" in pl for pl in prev_lines):
                    rephrase_bad_found = True
            if "rsplit" in line:
                fix_found = True
            if i > 420:
                break

    if rephrase_bad_found:
        return False, (
            "'return None' masih ada saat len(text)>200 di _try_claude_rephrase."
        )
    if not fix_found:
        return False, "rsplit tidak ditemukan di area _try_claude_rephrase."
    return True, "_try_claude_rephrase memotong di batas kata (rsplit), bukan return None."


def check_fix3_max_chars_setting() -> tuple[bool, str]:
    """FIX-3: assistant_reply harus membaca claude_assistant_reply_max_chars."""
    src = _read("src/ai/nlg/generator.py")
    if "claude_assistant_reply_max_chars" not in src:
        return False, (
            "claude_assistant_reply_max_chars tidak ditemukan di generator.py."
        )
    return True, "generator.py membaca claude_assistant_reply_max_chars dari settings."


def check_syntax(rel: str) -> tuple[bool, str]:
    """Syntax check Python file."""
    src = _read(rel)
    try:
        ast.parse(src)
        return True, f"{rel} — syntax OK."
    except SyntaxError as exc:
        return False, f"{rel} — SyntaxError: {exc}"


def check_nlg_unit_tests() -> tuple[bool, str]:
    """Jalankan NLG unit tests dari test_nlg_generator_custom.py."""
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "Testing"), pattern="test_nlg_generator_custom.py")
    runner = unittest.TextTestRunner(verbosity=0, stream=open("/dev/null", "w"))
    result = runner.run(suite)
    if result.wasSuccessful():
        return True, (
            f"{result.testsRun} test passed, 0 gagal."
        )
    failures = len(result.failures) + len(result.errors)
    return False, (
        f"{failures}/{result.testsRun} test gagal: "
        + "; ".join(str(f[1])[:80] for f in result.failures + result.errors)
    )


# ============================================================
# Main
# ============================================================
def main() -> int:
    checks = [
        ("Syntax: intent_registry.py",
         lambda: check_syntax("src/services/intent_registry.py")),
        ("Syntax: nlg/generator.py",
         lambda: check_syntax("src/ai/nlg/generator.py")),
        ("BUG-1: _gi loop terdefinisi",
         check_bug1_gi_loop),
        ("FIX-2: rephrase truncate di batas kata",
         check_fix2_rephrase_truncate),
        ("FIX-3: max_chars dari settings",
         check_fix3_max_chars_setting),
        ("NLG unit tests (5 test)",
         check_nlg_unit_tests),
    ]

    failed = 0
    for label, fn in checks:
        try:
            ok, msg = fn()
        except Exception as exc:
            ok, msg = False, f"EXCEPTION: {exc}"
        status = "OK  " if ok else "FAIL"
        print(f"{status}  {label:<40s}: {msg}")
        if not ok:
            failed += 1

    print()
    total = len(checks)
    if failed:
        print(f"FAIL — {failed}/{total} checks gagal.")
        return 1
    print(f"PASS — {total}/{total} checks lulus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
