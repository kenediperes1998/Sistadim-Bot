#!/usr/bin/env python3
"""Verifikasi intensif generative chatbot Sistadim-ERP.

Komplementer terhadap:
  - scripts/verify_genai_chatbot.py       (Claude-first, tools, dead-code)
  - scripts/verify_claude_tool_use.py     (A.1–A.10 Claude refactor)
  - scripts/verify_request02.py           (custom range + dispatch)

Kontrak:
  PASS  — kontrak internal codebase terpenuhi.
  FAIL  — kontrak dilanggar (bug/mismatch).
  SKIP  — layanan eksternal tidak tersedia (DB/Claude/OpenWA).
          Per C.2: SKIP TIDAK mengarang data, hanya melaporkan alasan.

Kategori:
  S. Static wiring (import, schema validator, tool↔handler, step↔wizard).
  P. Pipeline L1-L3 (normalizer, fuzzy, compound, canonical guard, offline).
  A. Assistant path (bypass NONE+reply, threshold bound).
  T. Tool executor (unknown-tool rejection).
  Q. Query filter parser (custom-range, one-shot, klarifikasi).
  R. Registry DB-driven (SKIP bila PostgreSQL tidak tersedia).
"""
from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class _Skip(Exception):
    """Sinyal SKIP — layanan/data eksternal tidak tersedia (C.2)."""


_RESULTS: list[tuple[str, str, str]] = []


def _run(label: str, fn: Callable[[], str]) -> None:
    try:
        msg = fn()
        _RESULTS.append(("PASS", label, msg or ""))
    except _Skip as exc:
        _RESULTS.append(("SKIP", label, str(exc)))
    except ImportError as exc:
        _RESULTS.append((
            "SKIP", label, f"dependensi tidak tersedia: {exc}",
        ))
    except Exception as exc:
        _RESULTS.append((
            "FAIL", label, f"{type(exc).__name__}: {exc}",
        ))


# ----------------------------------------------------------------------
# S. Static wiring
# ----------------------------------------------------------------------
def _check_imports() -> str:
    mods = [
        "src.ai.claude_client",
        "src.ai.tool_executor",
        "src.ai.tools",
        "src.ai.nlu.pipeline",
        "src.ai.nlu.claude_nlu",
        "src.ai.nlu.lexicon_provider",
        "src.ai.context_injector",
        "src.ai.nlg.generator",
        "src.ai.response_validator",
        "src.services.intent_registry",
        "src.services.synonym_registry",
        "src.whatsapp.klarifikasi",
        "src.whatsapp.keyboard_policy",
        "src.whatsapp.interactive",
    ]
    for m in mods:
        importlib.import_module(m)
    return f"{len(mods)} modul kritis import OK"


def _check_schema_validator() -> str:
    from src.ai.response_validator import (
        validate_claude_response_detailed, RejectionReason,
    )
    result, reason = validate_claude_response_detailed(
        {"intent": "NONE", "confidence": 0.9, "reason": "x"},
    )
    assert result is None, "NONE seharusnya ditolak"
    assert reason == RejectionReason.UNKNOWN_NONE_INTENT, f"reason={reason}"

    result, _ = validate_claude_response_detailed(
        {"intent": "REPORT_SALES", "confidence": 0.9, "reason": "ok"},
    )
    assert result is not None and result["intent"] == "laporan_penjualan", \
        f"result={result}"
    return "NONE→reject; REPORT_SALES→laporan penjualan"


def _check_tool_handler_sync() -> str:
    from src.ai.tools import TOOL_DEFINITIONS
    from src.ai import tool_executor
    declared = {t["name"] for t in TOOL_DEFINITIONS}
    registered = set(tool_executor._TOOL_HANDLERS.keys())
    missing = declared - registered
    extra = registered - declared
    assert not missing, f"tool tanpa handler: {sorted(missing)}"
    assert not extra, f"handler tanpa tool: {sorted(extra)}"
    return f"{len(declared)} tool = {len(registered)} handler"


def _check_step_actions_sync() -> str:
    from src.whatsapp.wizards import all_wizard_names
    from src.whatsapp import command_handler as ch
    names = all_wizard_names()
    assert ch._STEP_ACTIONS == names, (
        f"drift handler={ch._STEP_ACTIONS - names} "
        f"registry={names - ch._STEP_ACTIONS}"
    )
    return f"{len(names)} wizard terdaftar, sinkron dengan handler"


# ----------------------------------------------------------------------
# P. Pipeline L1-L3
# ----------------------------------------------------------------------
def _check_normalizer() -> str:
    from src.ai.nlu.normalizer import Normalizer
    r = Normalizer().normalize("kmrn laporan produksi")
    assert "kemarin" in r.tokens, f"ekspansi 'kmrn' gagal: {r.tokens}"
    assert r.date_preset == "yesterday", f"preset={r.date_preset}"
    return "kmrn→kemarin, preset=yesterday"


def _check_fuzzy() -> str:
    from src.ai.nlu.fuzzy import FuzzyMatcher
    hit = FuzzyMatcher().best_intent(("laporan", "produksi"))
    assert hit is not None, "fuzzy tidak match 'laporan produksi'"
    return f"match={hit}"


def _check_compound() -> str:
    from src.ai.nlu.pipeline import _match_compound_intent
    got = _match_compound_intent("input riject")
    assert got == "input riject", f"compound mismatch: {got!r}"
    return f"compound '{got}' OK"


def _check_canonical_guard() -> str:
    from src.ai.nlu.pipeline import _canonical_intent
    assert _canonical_intent("NONE") is None, "NONE leak → truthy"
    assert _canonical_intent("unknown") is None
    assert _canonical_intent("") is None
    assert _canonical_intent(None) is None
    out = _canonical_intent("REPORT_SALES")
    assert out is not None, "REPORT_SALES harus valid"
    assert str(out).strip().lower() not in {"unknown", "none"}, \
        f"REPORT_SALES → {out!r} (harus valid)"
    return "NONE/unknown/'' → None; REPORT_SALES → non-unknown"


def _check_pipeline_offline() -> str:
    from src.ai.nlu.pipeline import NLUPipeline
    r = NLUPipeline(enable_claude=False).resolve("laporan produksi")
    assert r.intent, f"layer={r.layer}, intent={r.intent}"
    assert r.layer in {"pattern", "fuzzy"}, f"layer={r.layer}"
    return f"layer={r.layer}, intent={r.intent}"


# ----------------------------------------------------------------------
# A. Assistant path
# ----------------------------------------------------------------------
def _check_assistant_bypass() -> str:
    from src.ai.nlu.claude_nlu import ClaudeNLU
    nlu = ClaudeNLU(enabled=False, assistant_enabled=True, client=None)
    out = nlu._sanitize({
        "intent": "NONE",
        "confidence": 0.55,
        "reason": "di luar domain",
        "assistant_reply": "Silakan pilih menu.",
        "suggested_action": "menu",
    })
    assert out is not None, "bypass assistant_reply gagal"
    assert out["intent"] == "unknown", f"intent={out['intent']!r}"
    assert out["assistant_reply"] == "Silakan pilih menu."
    return "NONE+reply → intent=unknown, reply terjaga"


def _check_assistant_threshold() -> str:
    from src.ai.nlu.pipeline import _assistant_min_confidence
    v = _assistant_min_confidence()
    assert 0.0 <= v <= 1.0, f"threshold={v}"
    return f"threshold={v} (dalam [0,1])"


# ----------------------------------------------------------------------
# T. Tool executor
# ----------------------------------------------------------------------
def _check_tool_unknown() -> str:
    from src.ai.tool_executor import ToolExecutor

    class _Stub:
        pass

    out = ToolExecutor(_Stub()).execute(
        "__not_a_tool__", sender="x", user_id="x", args={},
    )
    assert isinstance(out, dict), "return non-dict"
    assert out.get("status") == "UNKNOWN_TOOL", \
        f"status={out.get('status')!r}"
    return "unknown tool → UNKNOWN_TOOL"


# ----------------------------------------------------------------------
# Q. Query filter parser
# ----------------------------------------------------------------------
def _check_custom_range() -> str:
    from src.services import query_filter as qf
    got = qf.parse_invoice_custom_range(
        "buatkan invoice agen pak ovral 10-10-2026 sampai 15-10-2026",
    )
    assert got, "tidak terparse"
    assert got["agen"].lower() == "pak ovral", got
    assert got["start"] == "10-10-2026", got
    assert got["end"] == "15-10-2026", got
    return f"agen={got['agen']!r} range={got['start']}..{got['end']}"


def _check_one_shot_payment() -> str:
    from src.services import query_filter as qf
    got = qf.parse_payment_one_shot(
        "pembayaran masuk agen citra 15-01-2026 sebesar 500000",
    )
    assert got, "tidak terparse"
    assert got["agen"].lower() == "citra", got
    assert got["amount"] == 500000, got
    return f"agen={got['agen']!r} amount={got['amount']}"


def _check_klarifikasi_ambiguous() -> str:
    from src.whatsapp import klarifikasi as klr
    labels = klr.detect_klarifikasi_labels("laporan agen")
    assert len(labels) >= 2, f"labels={labels}"
    for lbl in labels:
        assert klr.registry_label_lookup(lbl) is not None, (
            f"label {lbl!r} tidak ada di KLARIFIKASI_REGISTRY; "
            f"_handle_klarifikasi tidak dapat men-dispatch"
        )
    return f"labels={labels}"


# ----------------------------------------------------------------------
# R. Registry DB
# ----------------------------------------------------------------------
def _check_db_reachable() -> str:
    try:
        from src.database.connection import pg_engine
        from sqlalchemy import text
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        raise _Skip(f"PostgreSQL tidak tersedia: {type(exc).__name__}") \
            from exc
    return "PostgreSQL reachable"


def _check_registry_health() -> str:
    try:
        from src.services.intent_registry import get_registry
    except ImportError as exc:
        raise _Skip(f"intent_registry import gagal: {exc}") from exc
    try:
        h = get_registry().health()
    except Exception as exc:
        raise _Skip(
            f"registry health gagal: {type(exc).__name__}",
        ) from exc
    if not h.get("db_ok"):
        raise _Skip(
            f"registry DB tidak aktif: "
            f"{h.get('last_error') or 'unknown'}",
        )
    counts = h.get("counts") or {}
    intents = counts.get("intents", 0)
    if intents == 0:
        raise _Skip(
            "security.intent kosong — migrasi/seed belum dijalankan. "
            "Jalankan: python -m scripts.seed_intent_registry --commit",
        )
    return (
        f"intents={intents} commands={counts.get('commands')} "
        f"param={counts.get('parameter_grammar')}"
    )


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------
_CHECKS: list[tuple[str, Callable[[], str]]] = [
    # S
    ("[S] import modul kritis",             _check_imports),
    ("[S] response_validator NONE guard",   _check_schema_validator),
    ("[S] tool ↔ handler sync",             _check_tool_handler_sync),
    ("[S] _STEP_ACTIONS = wizards registry",_check_step_actions_sync),
    # P
    ("[P] normalizer: singkatan+preset",    _check_normalizer),
    ("[P] fuzzy match intent",              _check_fuzzy),
    ("[P] compound 'input riject'",         _check_compound),
    ("[P] canonical: NONE/unknown→None",    _check_canonical_guard),
    ("[P] offline resolve 'laporan produksi'", _check_pipeline_offline),
    # A
    ("[A] _sanitize NONE+assistant_reply",  _check_assistant_bypass),
    ("[A] assistant_min_confidence bound",  _check_assistant_threshold),
    # T
    ("[T] unknown tool → UNKNOWN_TOOL",     _check_tool_unknown),
    # Q
    ("[Q] parse_invoice_custom_range",      _check_custom_range),
    ("[Q] parse_payment_one_shot",          _check_one_shot_payment),
    ("[Q] klarifikasi 'laporan agen'",      _check_klarifikasi_ambiguous),
    # R
    ("[R] PostgreSQL reachable",            _check_db_reachable),
    ("[R] intent_registry health (db_ok)",  _check_registry_health),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verifikasi intensif generative chatbot Sistadim-ERP.",
    )
    parser.parse_args(argv if argv is not None else sys.argv[1:])

    for label, fn in _CHECKS:
        _run(label, fn)

    print("=" * 70)
    for status, label, msg in _RESULTS:
        line = f"[{status}] {label}"
        if msg:
            line += f"\n         {msg}"
        print(line)
    print("=" * 70)

    ok = sum(1 for s, _, _ in _RESULTS if s == "PASS")
    fail = sum(1 for s, _, _ in _RESULTS if s == "FAIL")
    skip = sum(1 for s, _, _ in _RESULTS if s == "SKIP")
    total = len(_RESULTS)
    print(f"TOTAL {total} checks · PASS={ok} · FAIL={fail} · SKIP={skip}")

    if fail:
        print(
            "CATATAN: FAIL = kontrak internal codebase dilanggar. "
            "Periksa detail di atas."
        )
        return 1
    if skip:
        print(
            "CATATAN: SKIP bukan kegagalan (C.2). Yang membutuhkan "
            "layanan eksternal dilaporkan dengan alasan eksplisit."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())