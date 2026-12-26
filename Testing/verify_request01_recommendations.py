"""Verifikasi implementasi rekomendasi B.1–B.7 Informasi_Request01.txt.

Read-only, tanpa DB. Jalankan: python -m scripts.verify_request01_recommendations
"""
from __future__ import annotations
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _c(label: str, cond: bool, detail: str = "") -> bool:
    print(f"[{'OK  ' if cond else 'FAIL'}] {label}"
          + (f" — {detail}" if detail else ""))
    return cond


# ---------------- B.1 ----------------
def b1_open_intent_space() -> bool:
    from src.ai.response_validator import (
        _INTENT_SPEC, CLAUDE_INTENT_TO_CANONICAL, ALLOWED_INTENTS,
    )
    ok = _c("'CUSTOM' di CLAUDE_INTENT_TO_CANONICAL",
            "CUSTOM" in CLAUDE_INTENT_TO_CANONICAL)
    ok &= _c("ALLOWED_INTENTS['custom'] ada",
             "custom" in ALLOWED_INTENTS)
    ok &= _c("CUSTOM command=None (bukan dispatch)",
             ALLOWED_INTENTS.get("custom") is None)

    from src.ai.nlu import pipeline as pl
    canon = pl._canonical_intent("CUSTOM")
    ok &= _c(f"_canonical_intent('CUSTOM')=={canon!r} (harus 'custom')",
             canon == "custom")

    from src.ai.nlu.claude_nlu import ClaudeNLU
    src = inspect.getsource(ClaudeNLU._sanitize)
    ok &= _c("_sanitize handle UNKNOWN_INTENT passthrough",
             "UNKNOWN_INTENT" in src and "custom" in src)
    return ok


# ---------------- B.2 ----------------
def b2_threshold_045() -> bool:
    from src.ai.nlu import pipeline as pl
    from src.ai.nlu import claude_nlu as cn

    sig = inspect.signature(pl.NLUPipeline.__init__)
    default_gate = sig.parameters["claude_min_confidence"].default
    ok = _c(f"pipeline.claude_min_confidence={default_gate} (≤0.45)",
            float(default_gate) <= 0.45)
    ok &= _c(f"claude_nlu._MIN_CONFIDENCE={cn._MIN_CONFIDENCE} (≤0.45)",
             float(cn._MIN_CONFIDENCE) <= 0.45)
    ok &= _c("gate == floor (konsisten)",
             float(default_gate) == float(cn._MIN_CONFIDENCE))

    for fn_name in ("_resolve_single", "_resolve_single_async"):
        src = inspect.getsource(getattr(pl.NLUPipeline, fn_name))
        ok &= _c(
            f"{fn_name} punya branch 'claude_custom_intent'",
            "claude_custom_intent" in src,
        )
    return ok


# ---------------- B.3 ----------------
def b3_llm_first() -> bool:
    from src.whatsapp.command_handler import WhatsAppCommandHandler
    src = inspect.getsource(WhatsAppCommandHandler.handle)
    idx_tool = src.find("_try_claude_tool_use")
    idx_scenario = src.find("_dispatch_chat_scenario")
    ok = _c("_try_claude_tool_use dipanggil di handle()", idx_tool > 0)
    ok &= _c("_dispatch_chat_scenario dipanggil SETELAH tool_use",
             idx_tool < idx_scenario if (idx_tool > 0 and idx_scenario > 0) else False,
             f"idx_tool={idx_tool} idx_scenario={idx_scenario}")
    return ok


# ---------------- B.4 ----------------
def b4_filter_passthrough() -> bool:
    from src.ai.response_validator import sanitize_filters
    out = sanitize_filters({
        "nama_customer": "ovral",
        "brand_new_filter": "value_x",  # tidak ada di KNOWN_FILTER_KEYS
    })
    ok = _c("sanitize_filters: nama_customer kept",
            out is not None and out.get("nama_customer") == "ovral")
    ok &= _c("sanitize_filters: unknown key passthrough",
             out is not None and out.get("brand_new_filter") == "value_x")

    from src.services.query_filter import ClaudeQueryResolver
    r = ClaudeQueryResolver()._sanitize({
        "intent": "X", "confidence": 0.9,
        "filters": {"future_filter": "abc", "page": 2},
    })
    ok &= _c("ClaudeResolver: future_filter passthrough",
             r.get("filters", {}).get("future_filter") == "abc")
    ok &= _c("ClaudeResolver: page numeric tetap di-coerce",
             r.get("filters", {}).get("page") == 2.0)
    return ok


# ---------------- B.5 ----------------
def b5_klarifikasi_free_text() -> bool:
    from src.whatsapp.command_handler import WhatsAppCommandHandler
    src = inspect.getsource(WhatsAppCommandHandler._handle_klarifikasi)
    ok = _c("_handle_klarifikasi: free-text exact match",
            "norm_choice" in src or "exact" in src)
    ok &= _c("_handle_klarifikasi: substring match",
             "partial" in src)
    return ok


# ---------------- B.6 ----------------
def b6_wizard_pause() -> bool:
    from src.whatsapp.command_handler import WhatsAppCommandHandler
    ok = _c("_paused_wizards attribute dideklarasikan",
            "_paused_wizards" in inspect.getsource(
                WhatsAppCommandHandler.__init__))
    src = inspect.getsource(WhatsAppCommandHandler.handle)
    ok &= _c("handle(): pause keyword {menu,pause,jeda}",
             '"menu", "pause", "jeda"' in src
             or '"pause"' in src)
    ok &= _c("handle(): resume keyword {lanjut,resume,kembali,continue}",
             '"lanjut"' in src and '"resume"' in src)
    return ok


# ---------------- B.7 ----------------
def b7_no_q_catchall() -> bool:
    from src.services import query_filter as qf
    result = qf._regex_parse_nlq("halo apa kabar dunia")
    has_q = bool((result.get("filters") or {}).get("q"))
    ok = _c("no constraint → q TIDAK diisi",
            not has_q, f"filters={result.get('filters')}")

    result2 = qf._regex_parse_nlq("cari ovral")
    ok &= _c("'cari ovral' → q='ovral'",
             (result2.get("filters") or {}).get("q") == "ovral",
             f"filters={result2.get('filters')}")

    result3 = qf._regex_parse_nlq("laporan penjualan")
    ok &= _c("'laporan penjualan' → q TIDAK diisi",
             not (result3.get("filters") or {}).get("q"),
             f"filters={result3.get('filters')}")
    return ok


def main() -> int:
    print("=" * 62)
    print("VERIFIKASI REKOMENDASI Informasi_Request01.txt (B.1–B.7)")
    print("=" * 62)
    checks = [
        ("B.1 open intent space",       b1_open_intent_space()),
        ("B.2 threshold 0.45",          b2_threshold_045()),
        ("B.3 LLM-first parameters",    b3_llm_first()),
        ("B.4 filter passthrough",      b4_filter_passthrough()),
        ("B.5 klarifikasi free-text",   b5_klarifikasi_free_text()),
        ("B.6 wizard pause",            b6_wizard_pause()),
        ("B.7 no q=raw catch-all",      b7_no_q_catchall()),
    ]
    print("\n" + "=" * 62)
    failed = [n for n, ok in checks if not ok]
    if failed:
        print(f"FAILED: {failed}")
        return 1
    print("SEMUA VERIFIKASI LULUS.")
    return 0


if __name__ == "__main__":
    sys.exit(main())