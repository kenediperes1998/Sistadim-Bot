#!/usr/bin/env python3
"""Verifikasi sentralisasi + status Claude AI + perbaikan find_filters.

Jalankan dari root project:
    python scripts/audit_centralization.py

Tidak memanggil LLM (offline), tidak menulis ke DB, tidak memerlukan
kredensial. Hanya memverifikasi kontrak Python.
"""
from __future__ import annotations

import inspect
import sys
from datetime import date

# ---------------------------------------------------------------------------
# Bootstrap path
# ---------------------------------------------------------------------------
from pathlib import Path
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _ok(label: str, cond: bool, detail: str = "") -> None:
    mark = "✅" if cond else "❌"
    print(f"  {mark} {label}" + (f" — {detail}" if detail else ""))
    if not cond:
        global _failures
        _failures.append(label)


def _hr(title: str) -> None:
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


_failures: list[str] = []


# ===========================================================================
# 1. Signature find_filters (BUG-1)
# ===========================================================================
_hr("1. query_filter.find_filters — signature & backward-compat")
from src.services import query_filter as qf

sig = inspect.signature(qf.find_filters)
params = list(sig.parameters.values())
print(f"  signature: {sig}")

# Posisional ke-1 = text (wajib)
_ok(
    "parameter 1: text (positional)",
    params[0].name == "text"
    and params[0].kind == inspect.Parameter.POSITIONAL_OR_KEYWORD,
)

# Posisional ke-2 = entity (opsional, backward-compat)
_ok(
    "parameter 2: entity (optional, positional) — backward-compat",
    len(params) >= 2
    and params[1].name == "entity"
    and params[1].default is None
    and params[1].kind == inspect.Parameter.POSITIONAL_OR_KEYWORD,
)

# Keyword-only today
kw_names = [p.name for p in params if p.kind == inspect.Parameter.KEYWORD_ONLY]
_ok("parameter keyword-only: today", "today" in kw_names)

# Pemanggilan lama (2 positional) tidak error
try:
    result = qf.find_filters("laporan piutang kamal bulan ini", "piutang")
    _ok("call find_filters(text, entity) → OK", True, f"result={result}")
except TypeError as exc:
    _ok("call find_filters(text, entity) → OK", False, f"{exc}")

# Pemanggilan lain
for kwargs in (
    {},
    {"entity": "piutang"},
    {"today": date(2026, 10, 18)},
    {"entity": "piutang", "today": date(2026, 10, 18)},
):
    try:
        qf.find_filters("laporan penjualan kamal", **kwargs)
        _ok(f"find_filters(text, **{list(kwargs)}) → OK", True)
    except TypeError as exc:
        _ok(f"find_filters(text, **{list(kwargs)}) → OK", False, str(exc))


# ===========================================================================
# 2. ColumnMap.keterangan
# ===========================================================================
_hr("2. query_filter.ColumnMap — field keterangan")
cm = qf.ColumnMap()
_ok("ColumnMap memiliki atribut keterangan", hasattr(cm, "keterangan"))
_ok("default keterangan = None", getattr(cm, "keterangan", "MISSING") is None)

cm_rij = qf.ColumnMap(
    date="tanggal",
    sheet="_source_sheet",
    vehicle="mobil",
    driver="supir_kenek",
    product="nama_produk",
    shift="shift",
    keterangan="keterangan",
)
_ok("ColumnMap(keterangan='keterangan') valid", cm_rij.keterangan == "keterangan")


# ===========================================================================
# 3. filter_rows — handler keterangan (diagnostik AST + fungsional)
# ===========================================================================
_hr("3. query_filter.filter_rows — filter keterangan")

# --- 3a. Diagnostik source: apakah deklarasi & row-loop check ada? ---
src_filter_rows = inspect.getsource(qf.filter_rows)
has_decl = 'keterangan_q = _first_filter' in src_filter_rows
has_loop = 'col.keterangan' in src_filter_rows
_ok("deklarasi `keterangan_q = _first_filter(...)` ada", has_decl)
_ok("pemeriksaan `col.keterangan` di row loop ada", has_loop)

# --- 3b. Uji fungsional (yang seharusnya lulus setelah fix) ---
cm_rij = qf.ColumnMap(
    date="tanggal",
    sheet="_source_sheet",
    vehicle="mobil",
    driver="supir_kenek",
    product="nama_produk",
    shift="shift",
    keterangan="keterangan",
)
sample_rows = [
    {"tanggal": "2026-10-18", "mobil": "B1",
     "keterangan": "rusak", "nama_produk": "KT"},
    {"tanggal": "2026-10-18", "mobil": "B2",
     "keterangan": "ok", "nama_produk": "KT"},
]

filtered = qf.filter_rows(
    sample_rows,
    filters={"keterangan": "rusak"},
    period=qf.Period(None, None, "", ""),
    col=cm_rij,
)
_ok(
    "filter keterangan='rusak' → 1 baris",
    len(filtered) == 1 and filtered[0]["mobil"] == "B1",
    f"got={len(filtered)} (expect 1)",
)

filtered2 = qf.filter_rows(
    sample_rows,
    filters={},
    period=qf.Period(None, None, "", ""),
    col=cm_rij,
)
_ok("tanpa filter keterangan → 2 baris", len(filtered2) == 2)

# --- 3c. Uji pada ColumnMap default (keterangan=None) ---
filtered3 = qf.filter_rows(
    sample_rows,
    filters={"keterangan": "rusak"},
    period=qf.Period(None, None, "", ""),
    col=qf.ColumnMap(),   # keterangan=None default
)
_ok(
    "col.keterangan=None → filter diabaikan (tidak error)",
    len(filtered3) == 2,
    f"got={len(filtered3)} (expect 2)",
)

# --- 3d. Uji multi-token (split_multi_value: 'rusak,ok') ---
filtered4 = qf.filter_rows(
    sample_rows,
    filters={"keterangan": "rusak,ok"},
    period=qf.Period(None, None, "", ""),
    col=cm_rij,
)
_ok(
    "filter keterangan='rusak,ok' → 2 baris",
    len(filtered4) == 2,
    f"got={len(filtered4)} (expect 2)",
)

# --- 3e. Uji jika sisipan #3 diterapkan (whitelist Claude) ---
from src.services import query_filter as _qf2
_ok(
    "'keterangan' di _CLAUDE_FILTER_KEYS (untuk NLQ Claude)",
    "keterangan" in _qf2._CLAUDE_FILTER_KEYS,
    "opsional — hanya wajib jika NLQ harus mengenali keterangan"
)


# ===========================================================================
# 4. Claude AI — konfigurasi aktif
# ===========================================================================
_hr("4. Claude AI — status NLU + Personal Assistant")
try:
    from src.config.settings import settings

    _ok(
        "settings.claude_primary_nlu_enabled",
        bool(getattr(settings, "claude_primary_nlu_enabled", False)),
    )
    _ok(
        "settings.claude_assistant_enabled",
        bool(getattr(settings, "claude_assistant_enabled", True)),
    )
    _ok(
        "settings.claude_nlg_enabled",
        bool(getattr(settings, "claude_nlg_enabled", True)),
    )
    min_conf = float(getattr(settings, "claude_assistant_min_confidence", 0.4))
    _ok(
        "settings.claude_assistant_min_confidence ≤ 0.5 (aktif untuk pesan natural)",
        0.0 < min_conf <= 0.5,
        f"{min_conf}",
    )
    has_key = bool(str(getattr(settings, "claude_api_key", "") or "").strip())
    _ok(
        "settings.claude_api_key terisi (wajib untuk memanggil Claude)",
        has_key,
        "kosong → set CLAUDE_API_KEY di .env" if not has_key else "",
    )
except Exception as exc:
    _ok("load settings", False, str(exc))


# ===========================================================================
# 5. Pipeline wiring — Claude diprioritaskan
# ===========================================================================
_hr("5. NLU pipeline — urutan prioritas Claude")
from src.ai.nlu.pipeline import NLUPipeline
import src.ai.nlu.pipeline as _pl_mod

# Cek fungsi default resolve → harus True
_ok(
    "pipeline._resolve_claude_primary_default() = True",
    bool(_pl_mod._resolve_claude_primary_default()),
)

# Cek kode punya cabang claude_assistant_reply
src = inspect.getsource(_pl_mod)
_ok(
    "pipeline memuat cabang 'claude_assistant_reply'",
    "claude_assistant_reply" in src,
)
_ok(
    "pipeline memuat 'assistant_min_confidence'",
    "_assistant_min_confidence" in src,
)


# ===========================================================================
# 6. Ringkasan
# ===========================================================================
_hr("RINGKASAN")
if _failures:
    print(f"❌ {len(_failures)} pemeriksaan GAGAL:")
    for f in _failures:
        print(f"   - {f}")
    sys.exit(1)

print(f"✅ Semua pemeriksaan OK.")
sys.exit(0)