"""Verifikasi statis: variabel tak terdefinisi di _export_invoice_xlsx_response."""
from __future__ import annotations
import ast
import builtins
import sys

PATH = "api/routes/invoice.py"
FUNC = "_export_invoice_xlsx_response"


def _find_func(tree: ast.Module, name: str) -> ast.FunctionDef | None:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


def main() -> int:
    with open(PATH, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=PATH)

    fn = _find_func(tree, FUNC)
    if fn is None:
        print(f"FAIL: fungsi {FUNC} tidak ditemukan di {PATH}")
        return 1

    params = {a.arg for a in fn.args.args} | {a.arg for a in fn.args.kwonlyargs}
    assigned: set[str] = set()
    loaded: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                for sub in ast.walk(tgt):
                    if isinstance(sub, ast.Name):
                        assigned.add(sub.id)
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                loaded.add(node.id)

    builtin = set(dir(builtins))
    external = {
        "InvoiceReport", "HTTPException", "HTMLResponse", "Response", "quote",
        "_color_selection_html", "service", "logger",
    }
    undefined = loaded - assigned - params - builtin - external
    meaningful = {n for n in undefined if not n.startswith("_")}
    suspect = sorted(meaningful)

    print(f"Params   : {sorted(params)}")
    print(f"Assigned : {sorted(assigned)}")
    print(f"Undefined: {suspect}")

    hard_fail = any(n in {"start_date", "end_date"} for n in suspect)
    if hard_fail:
        print("HASIL: BUG CONFIRMED — start_date/end_date dipakai tanpa definisi.")
        return 2
    if suspect:
        print(f"HASIL: WARNING — variabel tak terdefinisi lain: {suspect}")
        return 1
    print("HASIL: OK — tidak ada variabel tak terdefinisi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())