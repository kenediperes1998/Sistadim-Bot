#!/usr/bin/env python3
# /home/nitesane98/Documents/Sistadim-ERP/scripts/deduplication_functions.py
"""deduplication_functions.py

Deteksi duplikasi fungsi/method di codebase Python menggunakan AST,
dilengkapi:
  - pelampiran source code
  - analisis otomatis per grup (Keterangan / Dampak / Penjelasan) dalam
    bahasa Indonesia
  - auto-save laporan ke folder audit (audit_00.txt, audit_01.txt, ...)

Tiga mode deteksi:
  [1] DUPLICATE BODIES   - body AST identik (docstring diabaikan)
  [2] DUPLICATE NAMES    - fungsi dengan nama sama di file/kelas berbeda
  [3] SAME QUALNAME      - method dengan Class.method sama di banyak tempat

Source attachment:
  --show-source-mode first|all|core|none

Analisis otomatis (Keterangan/Dampak/Penjelasan):
  Aktif secara default. Bisa dimatikan dengan --no-analysis.

Audit report (.txt):
  --save-report              Simpan ke /home/nitesane98/Documents/Sistadim-ERP/audit
  --save-report-dir DIR      Folder kustom (implies --save-report)
  Nama otomatis: audit_00.txt, audit_01.txt, ... (tidak menimpa)

Contoh:
    python -m scripts.deduplication_functions
    python -m scripts.deduplication_functions --save-report
    python -m scripts.deduplication_functions src/ --only body --show-source-mode core
    python -m scripts.deduplication_functions --grep "_to_float" --save-report
    python -m scripts.deduplication_functions --no-analysis
    python -m scripts.deduplication_functions --no-recommendation
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


try:
    from ast import unparse as _unparse
except ImportError:  # pragma: no cover - Python < 3.9
    def _unparse(node):
        return "<expr>"


try:
    from ast import unparse as _unparse_node
except ImportError:  # pragma: no cover
    _unparse_node = None


# ----------------------------------------------------------------------
# Audit report defaults
# ----------------------------------------------------------------------
DEFAULT_AUDIT_DIR = "/home/nitesane98/Documents/Sistadim-ERP/audit"
AUDIT_PREFIX = "audit_"
AUDIT_EXT = ".txt"


# Kata kunci kritikal → memicu refactoring diprioritaskan
_CRITICAL_KEYWORDS = (
    "authorize", "authorization", "auth", "permission", "scope",
    "password", "token", "jwt", "secret", "security",
    "validate", "verify", "verify_password", "check_password",
    "payment", "pembayaran", "invoice", "receivable", "piutang",
    "audit", "audit_log",
    "encrypt", "decrypt", "hash", "sign", "signature",
    "credit", "debit", "saldo",
)

# Nama fungsi yang mengarah ke `src/services/query_filter.py` di codebase ini
_QUERY_FILTER_HINTS = (
    "period", "date", "norm", "filter", "parse", "number", "to_number",
    "to_float", "to_int", "resolve_period", "parse_day_range",
)


# ----------------------------------------------------------------------
# AST helpers
# ----------------------------------------------------------------------
def _strip_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        if isinstance(body[0].value.value, str):
            return body[1:]
    return body


def _is_trivial(body: list[ast.stmt]) -> bool:
    if not body:
        return True
    if len(body) == 1:
        node = body[0]
        if isinstance(node, ast.Pass):
            return True
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return True
        if isinstance(node, ast.Return):
            if node.value is None:
                return True
            if isinstance(node.value, ast.Constant) and node.value.value is None:
                return True
    return False


def _normalize_ast(body: list[ast.stmt]) -> str:
    module = ast.Module(body=body, type_ignores=[])
    return ast.dump(module, annotate_fields=True, include_attributes=False)


def _signature(node) -> str:
    args = node.args
    parts: list[str] = []
    positional = list(getattr(args, "posonlyargs", [])) + list(args.args)
    defaults_start = len(positional) - len(args.defaults)
    for i, a in enumerate(positional):
        name = a.arg
        if i >= defaults_start:
            try:
                default = _unparse(args.defaults[i - defaults_start])
            except Exception:
                default = "..."
            name = f"{name}={default}"
        parts.append(name)

    if args.vararg:
        parts.append(f"*{args.vararg.arg}")
    elif args.kwonlyargs:
        parts.append("*")

    for kw, default in zip(args.kwonlyargs, args.kw_defaults):
        if default is not None:
            try:
                d = _unparse(default)
            except Exception:
                d = "..."
            parts.append(f"{kw.arg}={d}")
        else:
            parts.append(kw.arg)

    if args.kwarg:
        parts.append(f"**{args.kwarg.arg}")
    return ", ".join(parts)


# ----------------------------------------------------------------------
# Source extraction
# ----------------------------------------------------------------------
_FILE_CACHE: dict[Path, list[str]] = {}


def _read_lines(file: Path) -> list[str]:
    if file not in _FILE_CACHE:
        try:
            _FILE_CACHE[file] = file.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            _FILE_CACHE[file] = []
    return _FILE_CACHE[file]


def extract_source(file: Path, lineno: int, end_lineno: int) -> str:
    lines = _read_lines(file)
    start = max(0, lineno - 1)
    end = min(len(lines), end_lineno)
    return "\n".join(lines[start:end])


# ----------------------------------------------------------------------
# Audit report naming
# ----------------------------------------------------------------------
def _next_audit_path(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    n = 0
    while True:
        candidate = directory / f"{AUDIT_PREFIX}{n:02d}{AUDIT_EXT}"
        if not candidate.exists():
            return candidate
        n += 1
        if n > 99999:
            raise RuntimeError(
                f"Terlalu banyak file audit di {directory} (>{n - 1})."
            )


def _build_audit_header(args, root: Path, total_funcs: int,
                        report_format: str) -> str:
    return "\n".join([
        "=" * 78,
        "deduplication_functions.py - AUDIT REPORT",
        "=" * 78,
        f"Generated      : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Root           : {root}",
        f"Format         : {report_format}",
        f"Total funcs    : {total_funcs}",
        f"Only mode      : {args.only}",
        f"Min body       : {args.min_body}",
        f"Skip init      : {args.skip_init}",
        f"Grep           : {args.grep!r}",
        f"Source mode    : {args.show_source_mode}",
        f"Analysis       : {'on' if args.analysis else 'off'}",
        f"Recommendation : {'on' if args.recommendation else 'off'}",
        "=" * 78,
        "",
    ])


def _save_audit_report(
    output: str, args, root: Path, total_funcs: int, report_format: str,
) -> Path:
    directory = Path(args.save_report_dir).expanduser().resolve()
    path = _next_audit_path(directory)
    header = _build_audit_header(args, root, total_funcs, report_format)
    path.write_text(header + output, encoding="utf-8")
    return path


# ----------------------------------------------------------------------
# Model
# ----------------------------------------------------------------------
@dataclass
class FunctionInfo:
    name: str
    qualname: str
    file: Path
    lineno: int
    end_lineno: int
    args_signature: str
    body_hash: str
    body_size: int
    is_async: bool
    is_method: bool
    class_name: str | None
    docstring: str | None

    @property
    def line_count(self) -> int:
        return max(1, self.end_lineno - self.lineno + 1)

    def source(self) -> str:
        return extract_source(self.file, self.lineno, self.end_lineno)

    def source_hash(self) -> str:
        return hashlib.sha256(self.source().encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------
# Extraction
# ----------------------------------------------------------------------
def extract_functions(path: Path) -> list[FunctionInfo]:
    try:
        source = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        return []

    out: list[FunctionInfo] = []

    def visit(node, class_name: str | None = None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, class_name=child.name)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = _strip_docstring(list(child.body))
                if _is_trivial(body):
                    continue
                try:
                    normalized = _normalize_ast(body)
                except Exception:
                    continue
                bh = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
                qualname = f"{class_name}.{child.name}" if class_name else child.name
                out.append(FunctionInfo(
                    name=child.name,
                    qualname=qualname,
                    file=path,
                    lineno=child.lineno,
                    end_lineno=getattr(child, "end_lineno", None) or child.lineno,
                    args_signature=_signature(child),
                    body_hash=bh,
                    body_size=len(body),
                    is_async=isinstance(child, ast.AsyncFunctionDef),
                    is_method=class_name is not None,
                    class_name=class_name,
                    docstring=ast.get_docstring(child),
                ))
                visit(child, class_name=class_name)

    visit(tree)
    return out


def collect_functions(root: Path, ignore_dirs: set[str]) -> list[FunctionInfo]:
    funcs: list[FunctionInfo] = []
    for path in root.rglob("*.py"):
        if any(part in ignore_dirs for part in path.parts):
            continue
        funcs.extend(extract_functions(path))
    return funcs


# ----------------------------------------------------------------------
# Analysis
# ----------------------------------------------------------------------
def _group(funcs, key):
    g = defaultdict(list)
    for f in funcs:
        g[key(f)].append(f)
    return {k: v for k, v in g.items() if len(v) > 1}


def find_duplicates_by_body(funcs, min_body=2):
    return _group([f for f in funcs if f.body_size >= min_body], lambda f: f.body_hash)


def find_duplicates_by_name(funcs):
    return _group(funcs, lambda f: f.name)


def find_duplicates_by_qualname(funcs):
    return _group(funcs, lambda f: f.qualname)


# ======================================================================
# ANALISIS OTOMATIS: Keterangan / Dampak / Penjelasan
# ======================================================================
def _critical_keyword_hit(name: str) -> str | None:
    low = str(name or "").lower()
    for kw in _CRITICAL_KEYWORDS:
        if kw in low:
            return kw
    return None


def analyze_group(lst: list[FunctionInfo]) -> dict:
    n = len(lst)
    if not lst:
        return {"prioritas": "RENDAH", "keterangan": [], "dampak": [], "penjelasan": []}

    name = lst[0].name
    classes = sorted({f.class_name for f in lst if f.class_name})
    files = sorted({str(f.file) for f in lst})
    is_method_group = bool(classes) and all(f.is_method for f in lst)
    is_mixed = any(f.is_method for f in lst) and any(not f.is_method for f in lst)
    is_public = any(not f.name.startswith("_") for f in lst)
    has_async = any(f.is_async for f in lst)
    body_size = min(f.body_size for f in lst)
    line_counts = [f.line_count for f in lst]
    line_min, line_max = min(line_counts), max(line_counts)
    source_hashes = {f.source_hash() for f in lst}
    byte_identical = len(source_hashes) == 1
    per_copy_min = line_min
    redundant_lines = (n - 1) * per_copy_min
    total_lines = sum(line_counts)
    saving_pct = round(100.0 * redundant_lines / total_lines, 1) if total_lines else 0.0

    # -------------------- Prioritas --------------------
    score = 0
    if redundant_lines >= 100:
        score += 3
    elif redundant_lines >= 30:
        score += 2
    elif redundant_lines >= 10:
        score += 1
    if n >= 5:
        score += 3
    elif n >= 4:
        score += 2
    elif n >= 3:
        score += 1
    if is_public:
        score += 2
    if not byte_identical:
        score += 1
    if per_copy_min >= 30:
        score += 2
    elif per_copy_min >= 15:
        score += 1
    kw_hit = _critical_keyword_hit(name)
    if kw_hit:
        score += 2
    if score >= 5:
        prioritas = "TINGGI"
    elif score >= 3:
        prioritas = "SEDANG"
    else:
        prioritas = "RENDAH"

    # -------------------- KETERANGAN --------------------
    keterangan: list[str] = []
    if is_method_group:
        keterangan.append(
            f"Method `{name}` terduplikasi di {n} lokasi (method dari "
            f"{len(classes)} class berbeda: {', '.join(classes)})."
        )
    elif is_mixed:
        keterangan.append(
            f"Fungsi `{name}` terduplikasi di {n} lokasi "
            f"(campuran method class dan fungsi module-level)."
        )
    else:
        keterangan.append(
            f"Fungsi module-level `{name}` terduplikasi di {n} lokasi berbeda."
        )
    if line_min == line_max:
        keterangan.append(f"Ukuran per salinan: {body_size} statement ({line_min} baris).")
    else:
        keterangan.append(
            f"Ukuran per salinan: {body_size} statement ({line_min}-{line_max} baris)."
        )
    keterangan.append(
        f"Total baris redundan: {redundant_lines} baris "
        f"(potensi hemat {saving_pct}%)."
    )
    if byte_identical:
        keterangan.append(
            "Source bytes: identik byte-for-byte (copy-paste literal)."
        )
    else:
        keterangan.append(
            f"Source bytes: {len(source_hashes)} varian berbeda "
            f"(body AST tetap identik, formatting/komentar sudah divergen)."
        )
    if has_async and not all(f.is_async for f in lst):
        keterangan.append(
            "Campuran sync/async antar salinan — risiko salah pilih versi."
        )

    # -------------------- DAMPAK --------------------
    dampak: list[str] = [
        f"Setiap perubahan logika wajib disinkronkan manual di {n} file "
        f"({', '.join(Path(f).name for f in files)}).",
        "Bug yang diperbaiki di satu lokasi berisiko TIDAK diperbaiki di "
        "lokasi lain (drift).",
        f"Uji regresi harus menyentuh {n} jalur kode — biaya QA ~{n}×.",
        f"Codebase membengkak {redundant_lines} baris "
        f"(potensi hemat {saving_pct}%).",
    ]
    if is_public:
        dampak.append(
            "API publik (tanpa prefix `_`) terduplikasi — risiko kontrak berbeda."
        )
    if kw_hit:
        dampak.append(
            f"⚠️ Nama mengandung kata kunci kritikal `{kw_hit}` — "
            f"drift pada area otorisasi/keamanan/pembayaran/audit = risiko tinggi."
        )
    if has_async and not all(f.is_async for f in lst):
        dampak.append(
            "Campuran sync/async → pemanggil bisa salah menunggu (`await`)."
        )

    # -------------------- PENJELASAN --------------------
    penjelasan: list[str] = []
    if byte_identical:
        penjelasan.append(
            "Pola: **copy-paste literal** — semua salinan byte-identical."
        )
    else:
        penjelasan.append(
            "Pola: **copy-paste semantik** — body identik tapi sudah divergen."
        )
    if is_method_group and len(classes) >= 2:
        penjelasan.append(
            f"Kandidat kuat **mixin / base class / helper bersama** — "
            f"{len(classes)} class butuh logika yang sama."
        )
    elif is_method_group and len(classes) == 1:
        penjelasan.append(
            "Method identik dalam satu class → kandidat **private helper**."
        )
    reason_short = {
        "TINGGI": (
            f"{n} salinan"
            + (f", {redundant_lines} baris redundan" if redundant_lines else "")
            + (f", nama kritikal (`{kw_hit}`)" if kw_hit else "")
        ),
        "SEDANG": f"{n} salinan, potensi hemat {redundant_lines} baris",
        "RENDAH": f"salinan kecil (~{per_copy_min} baris × {n})",
    }[prioritas]
    penjelasan.append(f"Prioritas: **{prioritas}** — {reason_short}.")

    return {
        "prioritas": prioritas,
        "keterangan": keterangan,
        "dampak": dampak,
        "penjelasan": penjelasan,
    }


def _format_analysis_block(analysis: dict, *, indent: str = "    ") -> str:
    if not analysis or not analysis.get("keterangan"):
        return ""
    lines: list[str] = [""]
    lines.append(f"{indent}📝 KETERANGAN:")
    for item in analysis["keterangan"]:
        lines.append(f"{indent}   - {item}")
    lines.append("")
    lines.append(f"{indent}⚠️  DAMPAK:")
    for item in analysis["dampak"]:
        lines.append(f"{indent}   - {item}")
    lines.append("")
    lines.append(f"{indent}💡 PENJELASAN:")
    for item in analysis["penjelasan"]:
        lines.append(f"{indent}   - {item}")
    return "\n".join(lines)


# ======================================================================
# REKOMENDASI REFACTORING + SKENARIO
# ======================================================================
def _is_test_like(f: FunctionInfo) -> bool:
    path = str(f.file).lower().replace("\\", "/")
    return (
        "/test" in path
        or "/tests/" in path
        or path.endswith("_test.py")
        or "/test_" in path
        or f.name.startswith("test_")
        or f.name in ("setUp", "tearDown", "setup_method", "teardown_method")
    )


def _looks_like_deprecated_shim(f: FunctionInfo) -> bool:
    src = f.source().lower()
    if "deprecat" in src:
        return True
    if "warnings.warn" in src and "deprecat" in src:
        return True
    return False


def _is_thin_wrapper(f: FunctionInfo) -> bool:
    """Body ≤ 2 statement → biaya indirection tidak sepadan."""
    return f.body_size <= 2


def _estimate_effort(n: int, redundant_lines: int) -> str:
    if n >= 5 or redundant_lines >= 100:
        return "Tinggi (~2-4 jam)"
    if n >= 3 or redundant_lines >= 30:
        return "Sedang (~30-60 menit)"
    return "Rendah (~10-20 menit)"


def _scenario(title: str, steps: list[str], effort: str, risk: str,
              benefit: str) -> dict:
    return {
        "title": title,
        "steps": steps,
        "effort": effort,
        "risk": risk,
        "benefit": benefit,
    }


def _recommend_refactoring(lst: list[FunctionInfo]) -> dict:
    """Rekomendasi refactoring untuk satu grup duplikasi.

    Return dict:
        action        : EXTRACT_TO_* / KEEP_SEPARATE / DEFER
        reason        : str — alasan rekomendasi (utama untuk KEEP_SEPARATE)
        scenarios     : list[dict] — skenario konkret (kosong jika KEEP_SEPARATE)
        monitor_steps : list[str] — langkah monitoring (untuk KEEP_SEPARATE)
    """
    n = len(lst)
    name = lst[0].name
    classes = sorted({f.class_name for f in lst if f.class_name})
    files = sorted({str(f.file) for f in lst})
    sigs = {f.args_signature for f in lst}
    same_sig = len(sigs) == 1
    is_method_group = bool(classes) and all(f.is_method for f in lst)
    is_mixed = any(f.is_method for f in lst) and any(not f.is_method for f in lst)
    is_public = any(not f.name.startswith("_") for f in lst)
    is_async_mixed = (any(f.is_async for f in lst)
                      and not all(f.is_async for f in lst))
    body_min = min(f.body_size for f in lst)
    per_copy_lines = min(f.line_count for f in lst)
    redundant_lines = (n - 1) * per_copy_lines
    kw_hit = _critical_keyword_hit(name)
    is_thin = all(_is_thin_wrapper(f) for f in lst)
    file_names = ", ".join(Path(f).name for f in files)

    # ---------------- KEEP_SEPARATE cases ----------------
    if any(_is_test_like(f) for f in lst):
        return {
            "action": "KEEP_SEPARATE",
            "reason": (
                "Satu atau lebih lokasi berada di file test/fixture. "
                "Test isolation sengaja independen supaya perubahan pada satu "
                "test tidak mempengaruhi test lain. Konsolidasi di test "
                "biasanya antipattern (test coupling)."
            ),
            "scenarios": [],
            "monitor_steps": [
                "Jalankan deduplication_functions.py di CI untuk deteksi drift.",
                "Jika duplikasi > 100 baris, pertimbangkan shared fixture "
                "(pytest `conftest.py`).",
            ],
        }

    if any(_looks_like_deprecated_shim(f) for f in lst):
        return {
            "action": "KEEP_SEPARATE",
            "reason": (
                "Terdeteksi pola deprecation shim (fungsi wrapper untuk "
                "backward compatibility). Fungsi seperti ini sengaja tetap "
                "ada selama masa transisi. Refactor sekarang akan menghapus "
                "jembatan yang masih dibutuhkan pemanggil lama."
            ),
            "scenarios": [
                _scenario(
                    title="Jadwalkan penghapusan setelah periode deprecation",
                    steps=[
                        f"Cari pemanggil: `grep -rn '{name}' src/ api/ scripts/`",
                        "Update semua pemanggil ke fungsi pengganti",
                        "Setelah N minggu tanpa pemanggil, hapus shim",
                        "Hapus entry dari dokumentasi/changelog",
                    ],
                    effort="Rendah",
                    risk="Rendah",
                    benefit="Menghilangkan wrapper usang setelah migrasi selesai",
                ),
            ],
            "monitor_steps": [
                "Tambahkan `DeprecationWarning` di source shim (jika belum).",
            ],
        }

    if is_thin and not is_public:
        return {
            "action": "KEEP_SEPARATE",
            "reason": (
                f"Fungsi sangat kecil ({body_min} statement). Extraction "
                f"menambah lapisan indirection (function call overhead + "
                f"navigation cost di IDE) yang bisa melebihi manfaat "
                f"deduplikasi {redundant_lines} baris."
            ),
            "scenarios": [
                _scenario(
                    title="Konsolidasi opsional bila jumlah salinan bertambah",
                    steps=[
                        f"Monitor: bila n ≥ 5 atau redundan ≥ 30 baris, tinjau ulang.",
                        "Selama di bawah threshold: biarkan terpisah.",
                    ],
                    effort="Rendah",
                    risk="Rendah",
                    benefit="Menghindari overhead yang tidak perlu",
                ),
            ],
            "monitor_steps": [
                f"Jalankan dedup scan berkala; jika salinan bertambah ke ≥ 5, "
                f"tinjau ulang keputusan.",
            ],
        }

    # ---------------- DEFER case ----------------
    if is_mixed:
        return {
            "action": "DEFER",
            "reason": (
                "Campuran method (di dalam class) dan module-level function "
                "dengan body identik. Perlu keputusan desain dulu: apakah "
                "class benar-benar butuh method ini (self dependency) atau "
                "cukup memanggil fungsi module-level?"
            ),
            "scenarios": [
                _scenario(
                    title="Unifikasi ke module-level function",
                    steps=[
                        f"Pindahkan semua salinan ke fungsi module-level `_{name}_impl`",
                        f"Class yang butuh: `def {name}(self, ...): return _{name}_impl(self, ...)`",
                        "Jalankan test regresi semua caller",
                    ],
                    effort="Rendah",
                    risk="Rendah",
                    benefit="Signature sederhana, mudah di-test tanpa instance",
                ),
                _scenario(
                    title="Unifikasi ke mixin (class tetap punya method)",
                    steps=[
                        f"Buat `{name.title()}Mixin` berisi method `{name}`",
                        f"Class yang butuh: `class X({name.title()}Mixin):`",
                        f"Module-level function: delegasi ke `{name.title()}Mixin.{name}(...)`",
                    ],
                    effort="Sedang",
                    risk="Rendah",
                    benefit="Konsisten dengan pola OOP jika memang perlu self",
                ),
            ],
            "monitor_steps": [],
        }

    # ---------------- EXTRACT cases ----------------
    effort = _estimate_effort(n, redundant_lines)

    if not same_sig:
        return {
            "action": "EXTRACT_WITH_ADAPTER",
            "reason": (
                f"Body identik tetapi signature berbeda ({len(sigs)} varian). "
                f"Konsolidasi butuh adapter/wrapper atau parameterisasi fungsi "
                f"bersama agar semua caller tetap kompatibel."
            ),
            "scenarios": [
                _scenario(
                    title="Parameterized shared function",
                    steps=[
                        "Identifikasi parameter yang berbeda antar varian",
                        "Buat fungsi bersama dengan parameter extra (default nilai varian lama)",
                        f"Wrapper tiap varian: `def {name}_v1(...): return {name}_shared(..., extra=X)`",
                        "Jalankan test regresi tiap varian",
                    ],
                    effort=effort,
                    risk="Sedang",
                    benefit=f"Unifikasi ~{redundant_lines} baris dengan fleksibilitas parameter",
                ),
                _scenario(
                    title="Adapter wrapper (fungsi bersama + delegasi)",
                    steps=[
                        f"Buat `_{name}_impl` dengan signature lengkap (union argumen)",
                        f"Tiap varian jadi wrapper tipis yang memanggil `_{name}_impl`",
                        "Signature lama tidak berubah — caller lama tetap jalan",
                    ],
                    effort="Rendah",
                    risk="Rendah",
                    benefit="Zero breaking change, mudah di-rollback",
                ),
            ],
            "monitor_steps": [],
        }

    if is_method_group and len(classes) >= 2:
        mixin_name = "".join(p.capitalize() for p in name.strip("_").split("_")) + "Mixin"
        return {
            "action": "EXTRACT_TO_MIXIN",
            "reason": (
                f"Method identik muncul di {len(classes)} class berbeda "
                f"({', '.join(classes)}) dengan signature yang sama — "
                f"kandidat kuat mixin / base class."
            ),
            "scenarios": [
                _scenario(
                    title=f"Extract ke mixin `{mixin_name}`",
                    steps=[
                        f"Buat file `src/reports/mixins/{name.strip('_').lower()}.py` "
                        f"(atau lokasi sesuai domain)",
                        f"Definisikan `class {mixin_name}:` dengan method `{name}`",
                        f"Di tiap class: `class X({mixin_name}):` — hapus method duplikat",
                        "Jalankan test regresi untuk semua class terdampak",
                    ],
                    effort=effort,
                    risk="Rendah",
                    benefit=f"~{redundant_lines} baris hilang, single source of truth",
                ),
                _scenario(
                    title="Extract ke module-level function + delegasi",
                    steps=[
                        f"Buat `_{name}_impl(...)` di modul helper (tanpa self)",
                        f"Di tiap class: `def {name}(self, ...): return _{name}_impl(self, ...)`",
                        "Modul helper mudah di-unit-test tanpa instance",
                    ],
                    effort="Rendah",
                    risk="Rendah",
                    benefit="Test lebih sederhana; mixin bisa ditambahkan nanti",
                ),
            ],
            "monitor_steps": [],
        }

    if is_method_group and len(classes) == 1:
        return {
            "action": "EXTRACT_TO_PRIVATE_HELPER",
            "reason": (
                f"Method `{name}` duplikat di dalam satu class (`{classes[0]}`). "
                f"Konsolidasi cukup di internal class, tidak perlu ubah "
                f"struktur eksternal."
            ),
            "scenarios": [
                _scenario(
                    title=f"Extract ke private helper `_{name.strip('_')}_impl`",
                    steps=[
                        f"Buat method private `_{name.strip('_')}_impl(self, ...)` di class {classes[0]}",
                        f"Kedua method `{name}` delegasi ke `_{name.strip('_')}_impl`",
                        "Verifikasi signature publik tidak berubah",
                        "Jalankan test regresi class tersebut",
                    ],
                    effort=effort,
                    risk="Rendah",
                    benefit=f"~{redundant_lines} baris hilang dalam satu class",
                ),
            ],
            "monitor_steps": [],
        }

    # Module-level
    qf_hit = next(
        (kw for kw in _QUERY_FILTER_HINTS if kw in name.lower()),
        None,
    )
    if qf_hit:
        return {
            "action": "EXTRACT_TO_QUERY_FILTER",
            "reason": (
                f"Fungsi `{name}` module-level dengan signature sama. Nama "
                f"mengindikasikan domain `query_filter` (kata kunci "
                f"`{qf_hit}`) — codebase sudah punya "
                f"`src/services/query_filter.py` sebagai kandidat konsolidasi."
            ),
            "scenarios": [
                _scenario(
                    title="Delegasi ke `src/services/query_filter.py`",
                    steps=[
                        f"Cek apakah `query_filter` sudah punya fungsi setara `{name}`",
                        f"Jika ada: ganti salinan dengan `return qf.{name}(...)`",
                        f"Jika belum: tambahkan implementasi ke `query_filter` sebagai "
                        f"single source of truth",
                        "Jalankan test regresi pada seluruh caller",
                    ],
                    effort="Rendah",
                    risk="Rendah",
                    benefit=f"Reuse infrastruktur `query_filter` yang sudah teruji; "
                             f"~{redundant_lines} baris hilang",
                ),
                _scenario(
                    title="Modul util baru khusus",
                    steps=[
                        f"Buat `src/reports/_util.py` (atau `_shared.py`)",
                        f"Pindahkan implementasi `{name}` ke sana",
                        "Semua caller: `from ._util import " + name + "`",
                        "Jalankan test regresi",
                    ],
                    effort="Rendah",
                    risk="Rendah",
                    benefit="Modul terfokus tanpa mengganggu `query_filter`",
                ),
            ],
            "monitor_steps": [],
        }

    return {
        "action": "EXTRACT_TO_MODULE",
        "reason": (
            f"Fungsi `{name}` module-level dengan signature yang sama di "
            f"{n} lokasi berbeda — kandidat ekstraksi ke modul util bersama."
        ),
        "scenarios": [
            _scenario(
                title="Extract ke modul util bersama",
                steps=[
                    "Pilih/ciptakan modul util (mis. `src/utils/<domain>.py`)",
                    f"Pindahkan implementasi `{name}` ke sana",
                    f"Ganti semua salinan dengan `from ... import {name}`",
                    "Jalankan test regresi semua file terdampak",
                ],
                effort=effort,
                risk="Rendah",
                benefit=f"~{redundant_lines} baris hilang; single source of truth",
            ),
            _scenario(
                title="Fasad class stateless (utils sebagai namespace)",
                steps=[
                    f"Buat `class {name.title()}Helper:` dengan `@staticmethod` `{name}`",
                    f"Tiap caller: `{name.title()}Helper.{name}(...)`",
                    "Cocok jika utilities sering dipanggil berpasangan",
                ],
                effort="Sedang",
                risk="Rendah",
                benefit="Grouping utilities terkait untuk discoverability",
            ),
        ],
        "monitor_steps": [],
    }


def _format_recommendation_block(rec: dict, *, indent: str = "    ") -> str:
    if not rec or not rec.get("action"):
        return ""
    lines: list[str] = [""]
    lines.append(f"{indent}🔧 REKOMENDASI REFACTORING:")
    lines.append(f"{indent}   Aksi   : {rec['action']}")
    lines.append(f"{indent}   Alasan : {rec['reason']}")

    scenarios = rec.get("scenarios") or []
    if scenarios:
        lines.append("")
        for i, sc in enumerate(scenarios, 1):
            label = chr(ord("A") + i - 1)
            lines.append(f"{indent}   Skenario {label}: {sc['title']}")
            lines.append(f"{indent}     Effort : {sc['effort']}")
            lines.append(f"{indent}     Risiko : {sc['risk']}")
            lines.append(f"{indent}     Manfaat: {sc['benefit']}")
            lines.append(f"{indent}     Langkah:")
            for j, step in enumerate(sc["steps"], 1):
                lines.append(f"{indent}       {j}. {step}")
            if i < len(scenarios):
                lines.append("")

    monitor = rec.get("monitor_steps") or []
    if monitor:
        lines.append("")
        lines.append(f"{indent}   📊 Monitoring (karena tidak di-refactor sekarang):")
        for i, step in enumerate(monitor, 1):
            lines.append(f"{indent}     {i}. {step}")

    return "\n".join(lines)


# ----------------------------------------------------------------------
# Source rendering
# ----------------------------------------------------------------------
def _get_core_source(f: FunctionInfo) -> str:
    if _unparse_node is None:
        return "<ast.unparse requires Python 3.9+>"
    try:
        src = f.source()
        if not src.strip():
            return ""
        tree = ast.parse(src)
    except SyntaxError:
        return ""
    target = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == f.name:
            target = node
            break
    if target is None:
        return ""
    target.body = _strip_docstring(list(target.body))
    try:
        return _unparse_node(target)
    except Exception:
        return ""


def _format_source_block(source: str, start_line: int, *,
                         width: int = 100, max_lines: int = 80) -> str:
    if not source:
        return "│ <source unavailable>"
    lines = source.split("\n")
    truncated = False
    if max_lines > 0 and len(lines) > max_lines:
        truncated = True
        tail = len(lines) - max_lines
        lines = lines[:max_lines]
    else:
        tail = 0
    n_width = len(str(start_line + len(lines) - 1)) if lines else 1
    out: list[str] = []
    for i, line in enumerate(lines, start=start_line):
        display = line
        if width > 0 and len(display) > width:
            display = display[: width - 3] + "..."
        out.append(f"│ {i:>{n_width}} {display}")
    if truncated:
        out.append(f"│ ... (+{tail} lines truncated)")
    return "\n".join(out)


def _format_core_block(source: str, *, width: int = 100,
                       max_lines: int = 80) -> str:
    if not source:
        return "│ <core unavailable>"
    lines = source.split("\n")
    truncated = False
    if max_lines > 0 and len(lines) > max_lines:
        truncated = True
        tail = len(lines) - max_lines
        lines = lines[:max_lines]
    else:
        tail = 0
    out: list[str] = []
    for line in lines:
        display = line
        if width > 0 and len(display) > width:
            display = display[: width - 3] + "..."
        out.append(f"│ {display}")
    if truncated:
        out.append(f"│ ... (+{tail} lines truncated)")
    return "\n".join(out)


def _render_group_body(
    idx: int, h: str, lst: list[FunctionInfo], *,
    show_source: str, source_width: int, source_max_lines: int,
    analysis: dict | None = None,
    recommendation: dict | None = None,
) -> list[str]:
    lines: list[str] = [
        f"\n  [{idx}] hash={h[:12]}… — {len(lst)} occurrences"
    ]
    if analysis and analysis.get("prioritas"):
        lines.append(f"    Prioritas    : {analysis['prioritas']}")
    source_hashes = {f.source_hash() for f in lst}
    if len(source_hashes) == 1:
        lines.append(f"    Source bytes : identical across all {len(lst)} members")
    else:
        lines.append(
            f"    Source bytes : {len(source_hashes)} distinct variants "
            f"(reformatted / komentar berbeda; body_hash tetap sama)"
        )
    lines.append("    Members:")
    for f in lst:
        doc = f" | doc={f.docstring[:40]!r}" if f.docstring else ""
        lines.append(
            f"      {_loc(f)}  ::  {f.qualname}({f.args_signature}) "
            f"[{f.body_size} nodes, {f.line_count} lines]{doc}"
        )

    if show_source != "none" and lst:
        if show_source == "first":
            rep = lst[0]
            lines.append("")
            lines.append(f"    Source (identical across all {len(lst)} members):")
            lines.append(_format_source_block(
                rep.source(), rep.lineno,
                width=source_width, max_lines=source_max_lines,
            ))
        elif show_source == "all":
            for i, f in enumerate(lst, 1):
                lines.append("")
                lines.append(f"    Source [{i}/{len(lst)}] {_loc(f)}:")
                lines.append(_format_source_block(
                    f.source(), f.lineno,
                    width=source_width, max_lines=source_max_lines,
                ))
        elif show_source == "core":
            rep = lst[0]
            core = _get_core_source(rep)
            lines.append("")
            lines.append(
                "    Core (normalized AST — docstring stripped, canonical formatting):"
            )
            lines.append(_format_core_block(
                core, width=source_width, max_lines=source_max_lines,
            ))

    if analysis:
        block = _format_analysis_block(analysis, indent="    ")
        if block:
            lines.append(block)

    if recommendation:
        block = _format_recommendation_block(recommendation, indent="    ")
        if block:
            lines.append(block)

    return lines


# ----------------------------------------------------------------------
# Output helpers
# ----------------------------------------------------------------------
def _loc(f: FunctionInfo) -> str:
    try:
        rel = f.file.relative_to(Path.cwd())
    except ValueError:
        rel = f.file
    return f"{rel}:{f.lineno}"


def print_report(
    funcs, by_body, by_name, by_qualname, *,
    show_source: str = "first",
    source_width: int = 100,
    source_max_lines: int = 80,
    analysis_on: bool = True,
    recommendation_on: bool = True,
    stream=sys.stdout,
):
    p = lambda *a, **kw: print(*a, file=stream, **kw)  # noqa: E731

    p("=" * 78)
    p(f"SCAN RESULTS — {len(funcs)} functions/methods analyzed")
    p("=" * 78)

    p()
    p(f"[1] DUPLICATE BODIES — {len(by_body)} groups  "
      f"(source: {show_source}, analysis: {'on' if analysis_on else 'off'}, "
      f"recommendation: {'on' if recommendation_on else 'off'})")
    p("-" * 78)
    if not by_body:
        p("  (none)")
    else:
        for i, (h, lst) in enumerate(
            sorted(by_body.items(), key=lambda kv: -len(kv[1])), 1
        ):
            analysis = analyze_group(lst) if analysis_on else None
            rec = _recommend_refactoring(lst) if recommendation_on else None
            for line in _render_group_body(
                i, h, lst,
                show_source=show_source,
                source_width=source_width,
                source_max_lines=source_max_lines,
                analysis=analysis,
                recommendation=rec,
            ):
                p(line)

    p()
    p(f"[2] DUPLICATE NAMES — {len(by_name)} names")
    p("-" * 78)
    if not by_name:
        p("  (none)")
    else:
        for i, (n, lst) in enumerate(
            sorted(by_name.items(), key=lambda kv: -len(kv[1])), 1
        ):
            p(f"\n  [{i}] name={n!r} — {len(lst)} occurrences")
            for f in lst:
                p(f"      {_loc(f)}  ::  {f.qualname}({f.args_signature})")

    p()
    p(f"[3] SAME QUALNAME — {len(by_qualname)} qualnames")
    p("-" * 78)
    if not by_qualname:
        p("  (none)")
    else:
        for i, (q, lst) in enumerate(
            sorted(by_qualname.items(), key=lambda kv: -len(kv[1])), 1
        ):
            p(f"\n  [{i}] qualname={q!r} — {len(lst)} occurrences")
            for f in lst:
                p(f"      {_loc(f)}")

    p()
    p("=" * 78)
    p("SUMMARY")
    p("=" * 78)
    p(f"  Functions analyzed         : {len(funcs)}")
    p(f"  Duplicate body groups      : {len(by_body)}")
    p(f"  Duplicate name groups      : {len(by_name)}")
    p(f"  Duplicate qualname groups  : {len(by_qualname)}")
    redundant_funcs = sum(len(lst) - 1 for lst in by_body.values())
    redundant_lines = sum(f.line_count for lst in by_body.values() for f in lst[1:])
    p(f"  Redundant function copies  : {redundant_funcs} ({redundant_lines} lines)")

    if analysis_on and by_body:
        p()
        p("PRIORITAS RINGKAS")
        p("-" * 78)
        counter = {"TINGGI": 0, "SEDANG": 0, "RENDAH": 0}
        for lst in by_body.values():
            a = analyze_group(lst)
            counter[a["prioritas"]] = counter.get(a["prioritas"], 0) + 1
        p(f"  🚨 TINGGI : {counter.get('TINGGI', 0)} grup")
        p(f"  ⚠️  SEDANG : {counter.get('SEDANG', 0)} grup")
        p(f"  ℹ️  RENDAH : {counter.get('RENDAH', 0)} grup")

    if recommendation_on and by_body:
        p()
        p("REKOMENDASI RINGKAS")
        p("-" * 78)
        action_counter: dict[str, int] = defaultdict(int)
        for lst in by_body.values():
            rec = _recommend_refactoring(lst)
            action_counter[rec["action"]] += 1
        for action, count in sorted(action_counter.items(), key=lambda kv: -kv[1]):
            p(f"  {action:<32} : {count} grup")


# ----------------------------------------------------------------------
# Grep
# ----------------------------------------------------------------------
def _filter_groups_by_grep(groups: dict, pattern: re.Pattern) -> dict:
    out: dict = {}
    for h, lst in groups.items():
        if any(
            pattern.search(f.qualname) or pattern.search(f.source())
            for f in lst
        ):
            out[h] = lst
    return out


# ----------------------------------------------------------------------
# Save source to directory
# ----------------------------------------------------------------------
def _save_groups_to_dir(groups: dict, out_dir: Path, *,
                        analysis_on: bool = True,
                        recommendation_on: bool = True) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for i, (h, lst) in enumerate(
        sorted(groups.items(), key=lambda kv: -len(kv[1])), 1
    ):
        fname = f"group_{i:03d}_{h[:12]}.py.txt"
        path = out_dir / fname
        analysis = analyze_group(lst) if analysis_on else None
        rec = _recommend_refactoring(lst) if recommendation_on else None
        with path.open("w", encoding="utf-8") as fh:
            fh.write(f"# Duplicate group {i}\n")
            fh.write(f"# body_hash: {h}\n")
            fh.write(f"# occurrences: {len(lst)}\n")
            if analysis:
                fh.write(f"# prioritas: {analysis['prioritas']}\n")
            if rec:
                fh.write(f"# rekomendasi: {rec['action']}\n")
            source_hashes = {f.source_hash() for f in lst}
            if len(source_hashes) == 1:
                fh.write("# source_bytes: identical across all members\n")
            else:
                fh.write(
                    f"# source_bytes: {len(source_hashes)} distinct variants "
                    f"(reformatted / komentar berbeda)\n"
                )
            if analysis:
                fh.write("\n")
                fh.write("# " + "=" * 76 + "\n")
                fh.write("# ANALISIS\n")
                fh.write("# " + "=" * 76 + "\n")
                for key, label in (
                    ("keterangan", "KETERANGAN"),
                    ("dampak", "DAMPAK"),
                    ("penjelasan", "PENJELASAN"),
                ):
                    fh.write(f"#\n# {label}:\n")
                    for item in analysis[key]:
                        fh.write(f"#   - {item}\n")
            if rec:
                fh.write("\n")
                fh.write("# " + "=" * 76 + "\n")
                fh.write("# REKOMENDASI REFACTORING\n")
                fh.write("# " + "=" * 76 + "\n")
                fh.write(f"#\n# Aksi   : {rec['action']}\n")
                fh.write(f"# Alasan : {rec['reason']}\n")
                for k, sc in enumerate(rec.get("scenarios") or [], 1):
                    label = chr(ord("A") + k - 1)
                    fh.write(f"#\n# Skenario {label}: {sc['title']}\n")
                    fh.write(f"#   Effort : {sc['effort']}\n")
                    fh.write(f"#   Risiko : {sc['risk']}\n")
                    fh.write(f"#   Manfaat: {sc['benefit']}\n")
                    fh.write(f"#   Langkah:\n")
                    for j, step in enumerate(sc["steps"], 1):
                        fh.write(f"#     {j}. {step}\n")
                for mon in rec.get("monitor_steps") or []:
                    fh.write(f"#\n# Monitor: {mon}\n")
            fh.write("\n")

            for j, f in enumerate(lst, 1):
                fh.write("=" * 78 + "\n")
                fh.write(f"# [{j}/{len(lst)}] {f.qualname}({f.args_signature})\n")
                fh.write(f"# {_loc(f)}\n")
                fh.write("=" * 78 + "\n")
                fh.write(f.source() + "\n\n")
        written.append(path)
    return written


# ----------------------------------------------------------------------
# JSON output
# ----------------------------------------------------------------------
def _build_json(funcs, by_body, by_name, by_qualname,
                include_source: bool = True,
                analysis_on: bool = True,
                recommendation_on: bool = True):
    def _member(f: FunctionInfo) -> dict:
        payload = {
            "file": str(f.file),
            "line": f.lineno,
            "end_line": f.end_lineno,
            "qualname": f.qualname,
            "args": f.args_signature,
            "body_size": f.body_size,
            "line_count": f.line_count,
            "is_async": f.is_async,
            "is_method": f.is_method,
            "docstring": f.docstring,
            "body_hash": f.body_hash,
            "source_hash": f.source_hash(),
        }
        if include_source:
            payload["source"] = f.source()
        return payload

    bodies = {}
    for h, lst in by_body.items():
        entry = {"members": [_member(f) for f in lst]}
        if analysis_on:
            entry["analysis"] = analyze_group(lst)
        if recommendation_on:
            entry["refactoring"] = _recommend_refactoring(lst)
        bodies[h] = entry

    return {
        "total_functions": len(funcs),
        "duplicate_bodies": bodies,
        "duplicate_names": {
            n: [
                {"file": str(f.file), "line": f.lineno, "qualname": f.qualname}
                for f in lst
            ]
            for n, lst in by_name.items()
        },
        "duplicate_qualnames": {
            q: [
                {"file": str(f.file), "line": f.lineno, "args": f.args_signature}
                for f in lst
            ]
            for q, lst in by_qualname.items()
        },
    }


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------
def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Deduplication helper: deteksi duplikasi fungsi + "
                    "analisis + rekomendasi refactoring (bahasa Indonesia) "
                    "+ auto-save audit report.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--min-body", type=int, default=2)
    parser.add_argument(
        "--ignore", nargs="*",
        default=[".venv", "venv", "__pycache__", ".git", "node_modules",
                 "build", "dist", ".mypy_cache", ".pytest_cache", ".ruff_cache"],
    )
    parser.add_argument("--only", choices=["body", "name", "qualname", "all"],
                        default="all")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--save-hash-map", default=None)
    parser.add_argument("--skip-init", action="store_true")

    parser.add_argument(
        "--show-source-mode",
        choices=["first", "all", "core", "none"], default="first",
    )
    parser.add_argument("--source-width", type=int, default=100)
    parser.add_argument("--source-max-lines", type=int, default=80)
    parser.add_argument("--save-source", default=None, metavar="DIR")

    parser.add_argument("--grep", default=None, metavar="PATTERN")
    parser.add_argument("--grep-case-sensitive", action="store_true")

    parser.add_argument(
        "--no-analysis", dest="analysis", action="store_false",
        help="Matikan analisis (Keterangan/Dampak/Penjelasan).",
    )
    parser.set_defaults(analysis=True)

    parser.add_argument(
        "--no-recommendation", dest="recommendation", action="store_false",
        help="Matikan blok rekomendasi refactoring.",
    )
    parser.set_defaults(recommendation=True)

    parser.add_argument(
        "--save-report", action="store_true",
        help=f"Simpan laporan ke folder default: {DEFAULT_AUDIT_DIR}",
    )
    parser.add_argument(
        "--save-report-dir", default=DEFAULT_AUDIT_DIR, metavar="DIR",
    )

    args = parser.parse_args(argv)

    if args.save_report_dir != DEFAULT_AUDIT_DIR and not args.save_report:
        args.save_report = True

    root = Path(args.root).resolve()
    if not root.exists():
        print(f"error: {root} does not exist", file=sys.stderr)
        return 1

    print(f"Scanning: {root}", file=sys.stderr)
    funcs = collect_functions(root, set(args.ignore))
    if args.skip_init:
        funcs = [f for f in funcs if f.name != "__init__"]

    if not funcs:
        print("No functions found.", file=sys.stderr)
        return 0

    by_body = find_duplicates_by_body(funcs, args.min_body) if args.only in ("body", "all") else {}
    by_name = find_duplicates_by_name(funcs) if args.only in ("name", "all") else {}
    by_qualname = find_duplicates_by_qualname(funcs) if args.only in ("qualname", "all") else {}

    if args.grep:
        flags = 0 if args.grep_case_sensitive else re.IGNORECASE
        try:
            pattern = re.compile(args.grep, flags)
        except re.error as exc:
            print(f"error: invalid --grep pattern: {exc}", file=sys.stderr)
            return 1
        before = (len(by_body), len(by_name), len(by_qualname))
        by_body = _filter_groups_by_grep(by_body, pattern)
        by_name = _filter_groups_by_grep(by_name, pattern)
        by_qualname = _filter_groups_by_grep(by_qualname, pattern)
        after = (len(by_body), len(by_name), len(by_qualname))
        print(
            f"grep {args.grep!r}: "
            f"body {before[0]}→{after[0]}, "
            f"name {before[1]}→{after[1]}, "
            f"qualname {before[2]}→{after[2]}",
            file=sys.stderr,
        )

    if args.json:
        report_format = "JSON"
        output = json.dumps(
            _build_json(
                funcs, by_body, by_name, by_qualname,
                include_source=True,
                analysis_on=args.analysis,
                recommendation_on=args.recommendation,
            ),
            indent=2, default=str,
        )
        print(output)
    else:
        report_format = "TEXT"
        buf = io.StringIO()
        print_report(
            funcs, by_body, by_name, by_qualname,
            show_source=args.show_source_mode,
            source_width=args.source_width,
            source_max_lines=args.source_max_lines,
            analysis_on=args.analysis,
            recommendation_on=args.recommendation,
            stream=buf,
        )
        output = buf.getvalue()
        print(output)

    if args.save_report:
        try:
            saved_path = _save_audit_report(
                output, args, root, len(funcs), report_format,
            )
            print(f"\nReport saved → {saved_path}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"\nWARN: gagal menyimpan report: {exc}", file=sys.stderr)

    if args.save_hash_map:
        with open(args.save_hash_map, "w", encoding="utf-8") as fh:
            fh.write(
                "body_hash\tlocation\tqualname\targs_signature\tline_count\n"
            )
            for h, lst in by_body.items():
                for f in lst:
                    fh.write(
                        f"{h}\t{_loc(f)}\t{f.qualname}\t"
                        f"{f.args_signature}\t{f.line_count}\n"
                    )
        print(f"\nSaved body_hash map → {args.save_hash_map}", file=sys.stderr)

    if args.save_source:
        out_dir = Path(args.save_source).resolve()
        written = _save_groups_to_dir(
            by_body, out_dir,
            analysis_on=args.analysis,
            recommendation_on=args.recommendation,
        )
        print(
            f"\nSaved {len(written)} source groups → {out_dir}",
            file=sys.stderr,
        )
        for p in written:
            print(f"  {p}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())