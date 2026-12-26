# scripts/verify_patch3_fallback_nlg.py
import ast
import sys

PATH = "src/whatsapp/command_handler.py"
FALLBACK_MARKER = "Saya siap membantu. Ketik *MENU*"
FALLBACK_NAME = "_FALLBACK_ASSISTANT_REPLY"

with open(PATH, encoding="utf-8") as f:
    src = f.read()
tree = ast.parse(src)

# 1. Konstanta modul ada & non-empty
assigned_const = None
for node in tree.body:
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == FALLBACK_NAME:
                assigned_const = node.value
assert assigned_const is not None, f"{FALLBACK_NAME} tidak dideklarasi di modul-level"

# 2. Nilai konstanta masih sama (semantik) dengan literal lama
#    → cukup pastikan substring marker ada
const_src = ast.unparse(assigned_const)
assert FALLBACK_MARKER in const_src, "konstanta tidak memuat pesan fallback"

# 3. Fungsi _assistant_reply_result tidak lagi memuat literal langsung
target_fn = None
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name == "_assistant_reply_result":
        target_fn = node
        break
assert target_fn is not None, "_assistant_reply_result tidak ditemukan"

fn_src = ast.unparse(target_fn)
assert FALLBACK_MARKER not in fn_src, \
    "literal fallback MASIH ada di fungsi — patch belum diterapkan"

# 4. Fungsi memakai _FALLBACK_ASSISTANT_REPLY tepat 2×
name_uses = [
    n for n in ast.walk(target_fn)
    if isinstance(n, ast.Name) and n.id == FALLBACK_NAME
]
assert len(name_uses) == 2, \
    f"diharapkan 2 pemakaian, ditemukan {len(name_uses)}"

print("✅ Patch 3 OK: konstanta modul-level ada, fungsi bersih, dipakai 2×")