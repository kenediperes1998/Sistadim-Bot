# scripts/verify_bot_naturalness.py
"""Verifikasi perubahan naturalness bot (FIX-BOT-NATURAL).

Perbaikan dibanding versi sebelumnya:
  - sys.path otomatis menyertakan project root (bukan scripts/).
  - AST reader mengenali `frozenset({...})` dan variannya.
  - Marker [FIX-BOT-NATURAL] diperiksa sebagai WARNING (bukan failure),
    karena marker hanya dokumentasi traceability, bukan syarat runtime.
  - Tidak memerlukan .env / koneksi DB / WhatsApp.
"""
from __future__ import annotations

import ast
import os
import re
import sys

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

FAILURES: list[str] = []
WARNINGS: list[str] = []


def _check(label: str, condition: bool, detail: str = "", *, soft: bool = False) -> None:
    if condition:
        print(f"  ✅ {label}")
        return
    if soft:
        print(f"  ⚠️  {label}  {detail}")
        WARNINGS.append(label)
    else:
        print(f"  ❌ {label}  {detail}")
        FAILURES.append(label)


def _extract_frozenset(node: ast.AST):
    """Dukung: frozenset({...}), frozenset([...]), frozenset((...)),
    atau set/list literal langsung."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "frozenset"
        and node.args
    ):
        return ast.literal_eval(node.args[0])
    return ast.literal_eval(node)


def _find_module_const(path: str, name: str):
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == name:
            try:
                return _extract_frozenset(node.value)
            except Exception:
                return None
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == name:
                    try:
                        return _extract_frozenset(node.value)
                    except Exception:
                        return None
    return None


_BASIC_GREETINGS = {
    "hi", "hai", "halo", "hello", "hallo", "hei",
    "pagi", "siang", "sore", "malam",
}
_NEW_GREETINGS = {
    "selamat pagi", "selamat siang", "selamat sore", "selamat malam",
    "assalamualaikum", "assalamu alaikum", "salam", "permisi",
}
_OLD_LITERALS = (
    "Sistem sedang gangguan, coba lagi sebentar.",
    "❌ Permintaan tidak dapat diproses.",
    "❌ Akun tidak aktif. Silakan hubungi administrator.",
)


def verify_whatsapp_live() -> None:
    print("\n[1] api/routes/whatsapp_live.py")
    path = os.path.join(_PROJECT_ROOT, "api/routes/whatsapp_live.py")
    if not os.path.isfile(path):
        FAILURES.append(f"file tidak ada: {path}")
        print(f"  ❌ file tidak ada: {path}")
        return
    src = open(path, encoding="utf-8").read()

    greetings = _find_module_const(path, "_GREETING_WORDS")
    _check("_GREETING_WORDS dideklarasi", greetings is not None)
    if isinstance(greetings, (set, frozenset)):
        _check("sapaan lama tetap ter-cover",
               _BASIC_GREETINGS.issubset(greetings),
               detail=f"hilang={_BASIC_GREETINGS - greetings}")
        _check("sapaan natural baru ada",
               _NEW_GREETINGS.issubset(greetings),
               detail=f"hilang={_NEW_GREETINGS - greetings}")

    for name, hint in (
        ("_ERR_MSG_GATEWAY", "Maaf"),
        ("_ERR_MSG_GENERIC", "Maaf"),
        ("_ERR_MSG_INACTIVE", "Akun"),
    ):
        val = _find_module_const(path, name)
        _check(f"{name} dideklarasi", val is not None)
        if isinstance(val, str):
            _check(f"{name} memuat '{hint}'", hint in val)

    for old in _OLD_LITERALS:
        _check(f"literal lama hilang: {old[:35]!r}", old not in src)

    _check("marker [FIX-BOT-NATURAL] ada",
           "[FIX-BOT-NATURAL]" in src, soft=True)


def verify_command_handler() -> None:
    print("\n[2] src/whatsapp/command_handler.py")
    path = os.path.join(_PROJECT_ROOT, "src/whatsapp/command_handler.py")
    if not os.path.isfile(path):
        FAILURES.append(f"file tidak ada: {path}")
        print(f"  ❌ file tidak ada: {path}")
        return
    src = open(path, encoding="utf-8").read()

    greetings = _find_module_const(path, "_GREETING_WORDS")
    _check("_GREETING_WORDS dideklarasi", greetings is not None)
    if isinstance(greetings, (set, frozenset)):
        _check("sapaan natural baru ada di handler",
               _NEW_GREETINGS.issubset(greetings))

    _check("fast-path pakai _GREETING_WORDS",
           "raw.lower() in _GREETING_WORDS" in src)

    _check(
        "literal greeting lama di fast-path hilang",
        not re.search(
            r'"hi",\s*"hai",\s*"halo",\s*"hello",\s*"hallo",\s*"hei",\s*'
            r'"pagi",\s*"siang",\s*"sore",\s*"malam",',
            src,
        ),
    )

    _check("_FALLBACK_ASSISTANT_REPLY terdefinisi",
           "_FALLBACK_ASSISTANT_REPLY" in src)
    uses = src.count("text = _FALLBACK_ASSISTANT_REPLY")
    _check("_FALLBACK_ASSISTANT_REPLY dipakai ≥2×", uses >= 2,
           detail=f"ditemukan {uses}")

    _check("marker [FIX-BOT-NATURAL] ada",
           "[FIX-BOT-NATURAL]" in src, soft=True)


if __name__ == "__main__":
    try:
        verify_whatsapp_live()
    except Exception as exc:
        import traceback
        traceback.print_exc()
        FAILURES.append(f"verify_whatsapp_live crash: {exc}")

    try:
        verify_command_handler()
    except Exception as exc:
        import traceback
        traceback.print_exc()
        FAILURES.append(f"verify_command_handler crash: {exc}")

    print()
    if WARNINGS:
        print(f"⚠️  {len(WARNINGS)} warning (tidak menggagalkan):")
        for w in WARNINGS:
            print(f"   - {w}")
    if FAILURES:
        print(f"\n❌ {len(FAILURES)} failure:")
        for f in FAILURES:
            print(f"   - {f}")
        sys.exit(1)
    print("\n✅ Semua assertion keras lulus.")