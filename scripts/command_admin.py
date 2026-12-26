#!/usr/bin/env python3
"""Command Admin — CRUD + catalog + auto-detect perintah (DB-only, idempotent).

[FIX-COMMAND-ADMIN] 2026-10-21
    * add / update / delete / resolve / list / catalog / verify
    * [NEW] `--auto-detect`: deteksi reference otomatis via token overlap
      terhadap `security.intent` (command / intent_key / claude_schema)
      dikombinasikan dengan whitelist handler di `intent_registry.py`.

    Semua perubahan DB hanya ke `security.parameter_grammar`.

  ================================================================
  AUTO-DETECT — bagaimana ia bekerja
  ================================================================

  Untuk setiap intent aktif dengan handler aman (lolos
  `_SAFE_HANDLERS` + `_allowed_methods`), bangun trigger phrase:

      trigger_phrases = {
        intent.command.lower()          (bila non-NULL)
        intent.intent_key.replace('_',' ').lower()
        intent.claude_schema.replace('_',' ').lower()  (bila non-NULL)
      }

  Skor kandidat untuk input phrase:
    1. Prefix-exact dengan parameter opsional (BEST):
         input.startswith(trigger + " " + <param>)   → score = 1.0
         syarat: handler mendukung param
                                                        (supports_param=True)
       bila handler TIDAK mendukung param → score = 0.6 + reason
                                                (param_unsupported)

    2. Exact match tanpa param (input == trigger):
         score = 1.0 (param=None)

    3. Token overlap fallback:
         score = |input∩trigger| / |trigger| * 0.5

  Threshold kandidat: score > 0.3.

  Selection rule:
    * unique      : tepat 1 kandidat → auto-pakai
    * dominant    : top ≥ 0.95 dan selisih vs #2 ≥ 0.15 → auto-pakai
    * ambiguous   : > 1 kandidat berdekatan → GAGAL, user pilih --equals
    * param_unsupported : kandidat ada tapi handler tidak pakai param
                          → GAGAL (inilah kasus "laporan komisi pak ovral")
    * no_candidates : tidak ada trigger match → GAGAL

  Semua kegagalan mencetak daftar kandidat + handler + reason,
  kemudian user memilih salah satu lewat --equals (mutually exclusive
  dengan --auto-detect).

Subcommands:
    resolve <phrase>
    add     <phrase> (--equals <ref> | --auto-detect) [--commit] [--force]
                     [--priority N] [--pattern-override REGEX]
    update  <phrase> (--equals <ref> | --auto-detect) [--commit]
                     [--priority N] [--pattern-override REGEX]
    delete  <phrase>               [--commit]
    list    [--ptype <TYPE>]       [--include-manual]
    catalog [--verbose] [--json] [--status S] [--intent-key K] [--gaps]
            (alias: commands)
    verify

Contoh:
    # Reference eksplisit (mode lama)
    python -m scripts.db.command_admin add "laporan tagihan pak ovral" \\
        --equals "laporan invoice pak ovral" --commit

    # Auto-detect
    python -m scripts.db.command_admin add "laporan faktur pak ovral" \\
        --auto-detect

    # Auto-detect + apply (bila unique / dominant)
    python -m scripts.db.command_admin add "laporan faktur pak ovral" \\
        --auto-detect --commit
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve()
ROOT = _HERE
while ROOT.parent != ROOT and not (ROOT / "src").is_dir():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("command_admin")


# ============================================================
# Konstanta
# ============================================================
_PARAM_CAPTURE_CLASS = r"([a-zA-Z][a-zA-Z0-9 .&'/-]+?)"
_OPTIONAL_HONORIFIC = r"(?:(?:agen|customer|pelanggan|agent)\s+){0,2}"
_AUTO_MARKER = r"(?#CMD_ADMIN_AUTO)"
_TRAILING_HONORIFICS = {"agen", "customer", "pelanggan", "agent"}
_MAX_PATTERN_LEN = 500

_PARAM_CAPTURE_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9 .&'/-]*")

# Handler methods yang secara eksplisit menerima parameter sebagai nama
# (agen/customer/invoice). Basis: whitelist literal di
# `intent_registry.py::_SAFE_METHODS_BY_CLASS` + pola seed di
# `seed_intent_registry.py::_EXTRA_COMMANDS`.
_PARAM_HANDLER_METHODS: frozenset[str] = frozenset({
    "detail_agent", "by_agent", "by_customer",
    "find_invoice", "detail_invoice", "detail_agen",
})
# Suffix intent_key yang menandakan intent "single-param":
_PARAM_INTENT_SUFFIXES: tuple[str, ...] = ("_agent", "_customer", "_detail")
_PARAM_INTENT_SUBSTRINGS: tuple[str, ...] = ("_list_agent",)


# ============================================================
# Registry
# ============================================================
def _registry():
    from src.services.intent_registry import get_registry
    r = get_registry()
    r.reload()
    return r


def _resolve_phrase(phrase: str) -> tuple[str | None, str | None] | None:
    return _registry().get_parameter(phrase)


# ============================================================
# DB helpers
# ============================================================
def _pattern_compiles(pattern: str) -> bool:
    try:
        re.compile(pattern, re.IGNORECASE)
    except re.error:
        return False
    return True


def _ptype_has_handler(ptype: str) -> bool:
    with pg_engine.connect() as conn:
        row = conn.execute(text(
            "SELECT 1 FROM security.intent_command "
            "WHERE intent_key = :k AND is_active = TRUE LIMIT 1"
        ), {"k": ptype}).fetchone()
    return row is not None


def _min_priority_for(ptype: str) -> int:
    with pg_engine.connect() as conn:
        row = conn.execute(text(
            "SELECT MIN(priority) FROM security.parameter_grammar "
            "WHERE parameter_type = :pt AND is_active = TRUE"
        ), {"pt": ptype}).fetchone()
    return int(row[0]) if row and row[0] is not None else 100


def _find_auto_patterns(phrase: str) -> list[dict]:
    with pg_engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT grammar_id, parameter_type, pattern, priority, "
            "       transform, extract_group, is_active "
            "FROM security.parameter_grammar "
            "WHERE is_active = TRUE "
            "  AND position(:_marker in pattern) > 0 "
            "ORDER BY grammar_id"
        ), {"_marker": _AUTO_MARKER}).fetchall()

    target = " ".join(str(phrase or "").lower().split())
    result: list[dict] = []
    for r in rows:
        pattern = str(r[2])
        try:
            if re.search(pattern, target, re.IGNORECASE):
                result.append(dict(r._mapping))
        except re.error:
            continue
    return result


def _find_auto_patterns_exact(phrase: str) -> list[dict]:
    with pg_engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT grammar_id, parameter_type, pattern, priority, "
            "       transform, extract_group, is_active "
            "FROM security.parameter_grammar "
            "WHERE is_active = TRUE "
            "  AND position(:_marker in pattern) > 0 "
            "ORDER BY grammar_id"
        ), {"_marker": _AUTO_MARKER}).fetchall()

    target = " ".join(str(phrase or "").lower().split())
    result: list[dict] = []
    for r in rows:
        pattern = str(r[2])
        try:
            if re.fullmatch(pattern, target, re.IGNORECASE):
                result.append(dict(r._mapping))
        except re.error:
            continue
    return result


# ============================================================
# Pattern generation
# ============================================================
def _resolve_target_prefix(
    target_phrase: str,
    ref_param: str,
) -> str | None:
    target_norm = " ".join(str(target_phrase or "").split())
    param_norm = str(ref_param or "").strip()
    if not param_norm:
        return None
    if not target_norm.lower().endswith(param_norm.lower()):
        return None
    return target_norm[: -len(param_norm)].strip()


def _build_auto_pattern(
    target_phrase: str,
    ref_param: str,
) -> str | None:
    prefix = _resolve_target_prefix(target_phrase, ref_param)
    if prefix is None:
        return None
    tokens = prefix.split()
    while tokens and tokens[-1].lower() in _TRAILING_HONORIFICS:
        tokens = tokens[:-1]
    if not tokens:
        return None

    prefix_regex = r"\b" + r"\s+".join(re.escape(t) for t in tokens) + r"\s+"
    pattern = (
        prefix_regex
        + _OPTIONAL_HONORIFIC
        + _PARAM_CAPTURE_CLASS
        + r"\s*$"
        + _AUTO_MARKER
    )
    if len(pattern) > _MAX_PATTERN_LEN:
        return None
    if not _pattern_compiles(pattern):
        return None
    return pattern


def _ensure_marker(pattern: str) -> str:
    if _AUTO_MARKER in pattern:
        return pattern
    return pattern + _AUTO_MARKER


# ============================================================
# AUTO-DETECT — helpers
# ============================================================
def _intent_supports_param(intent_key: str, cmd: Any) -> bool:
    """True bila handler menerima `parameter` sebagai nama agen/customer."""
    method = (getattr(cmd, "handler_method", "") or "").lower()
    if method in _PARAM_HANDLER_METHODS:
        return True
    extra = getattr(cmd, "extra_kwargs", None) or {}
    if isinstance(extra, dict) and extra.get("param_name"):
        return True
    ik = str(intent_key or "").lower()
    if method == "generate":
        if any(ik.endswith(s) for s in _PARAM_INTENT_SUFFIXES):
            return True
        if any(sub in ik for sub in _PARAM_INTENT_SUBSTRINGS):
            return True
    return False


def _handler_is_safe(hclass: str, hmethod: str) -> tuple[bool, str]:
    """Gate 2+3 dari catalog — return (ok, reason)."""
    from src.services.intent_registry import _SAFE_HANDLERS, _allowed_methods
    module, _, cls = str(hclass or "").partition(":")
    if not module or not cls:
        return False, f"handler_class format tidak valid: {hclass!r}"
    if (module, cls) not in _SAFE_HANDLERS:
        return False, f"handler_class {cls!r} tidak ada di _SAFE_HANDLERS"
    if hmethod not in _allowed_methods(hclass):
        return False, f"handler_method {hmethod!r} tidak di whitelist"
    return True, ""


def _build_triggers(intent_info: Any) -> list[tuple[str, str]]:
    """Return list (trigger_phrase, source) untuk intent."""
    out: list[tuple[str, str]] = []
    command = getattr(intent_info, "command", None)
    if command:
        out.append((
            " ".join(str(command).lower().replace("_", " ").split()),
            "command",
        ))
    ik = str(getattr(intent_info, "intent_key", "") or "")
    if ik:
        out.append((
            " ".join(ik.lower().replace("_", " ").split()),
            "intent_key",
        ))
    schema = getattr(intent_info, "claude_schema", None)
    if schema:
        out.append((
            " ".join(str(schema).lower().replace("_", " ").split()),
            "claude_schema",
        ))
    return out


def _score_trigger_against_input(
    phrase_norm: str,
    trigger: str,
    *,
    supports_param: bool,
) -> tuple[float, str | None]:
    """Return (score, detected_param_or_None)."""
    if not trigger:
        return 0.0, None

    # 1. Exact trigger match, no param
    if phrase_norm == trigger:
        return 1.0, None

    # 2. Prefix match with trailing param
    if phrase_norm.startswith(trigger + " "):
        remainder = phrase_norm[len(trigger) + 1:].strip()
        if remainder and _PARAM_CAPTURE_RE.fullmatch(remainder):
            if supports_param:
                return 1.0, remainder
            # handler doesn't consume param → misleading
            return 0.6, remainder
        return 0.4, None

    # 3. Token overlap fallback
    input_tokens = set(phrase_norm.split())
    trigger_tokens = set(trigger.split())
    if not trigger_tokens:
        return 0.0, None
    overlap = len(input_tokens & trigger_tokens)
    if overlap == 0:
        return 0.0, None
    return (overlap / len(trigger_tokens)) * 0.5, None


def _auto_detect_ref(
    phrase: str,
) -> tuple[str | None, str | None, list[dict], str]:
    """Return (ref_param, ref_ptype, candidates, reason)."""
    phrase_norm = " ".join(str(phrase or "").lower().split())
    if not phrase_norm:
        return None, None, [], "no_candidates"

    try:
        reg = _registry()
    except Exception as exc:  # noqa: BLE001
        log.warning("Registry load gagal: %s", exc)
        return None, None, [], "no_candidates"

    candidates: list[dict] = []
    for info in reg.all_intents():
        cmd = reg.get_command(info.intent_key)
        if cmd is None:
            continue
        ok, _ = _handler_is_safe(cmd.handler_class, cmd.handler_method)
        if not ok:
            continue

        supports_param = _intent_supports_param(info.intent_key, cmd)
        best_score = 0.0
        best_param: str | None = None
        best_source = ""
        best_trigger = ""

        for trig, source in _build_triggers(info):
            score, param = _score_trigger_against_input(
                phrase_norm, trig, supports_param=supports_param,
            )
            if score > best_score:
                best_score = score
                best_param = param
                best_source = source
                best_trigger = trig

        if best_score <= 0.3:
            continue

        candidates.append({
            "intent_key": info.intent_key,
            "command": info.command,
            "claude_schema": info.claude_schema,
            "handler": f"{cmd.handler_class}::{cmd.handler_method}",
            "supports_param": supports_param,
            "trigger": best_trigger,
            "trigger_source": best_source,
            "param": best_param,
            "score": round(best_score, 3),
        })

    candidates.sort(key=lambda c: (-c["score"], c["intent_key"]))

    if not candidates:
        return None, None, [], "no_candidates"

    # Reject misleading candidates (param terdeteksi tapi handler tidak pakai).
    primary = [
        c for c in candidates
        if c["param"] is None or c["supports_param"]
    ]
    if not primary:
        return None, None, candidates, "param_unsupported"

    if len(primary) == 1:
        c = primary[0]
        return c["param"], c["intent_key"], candidates, "unique"

    top, second = primary[0], primary[1]
    if top["score"] >= 0.95 and (top["score"] - second["score"]) >= 0.15:
        return top["param"], top["intent_key"], candidates, "dominant"

    return None, None, candidates, "ambiguous"


def _render_auto_detect(
    phrase: str,
    candidates: list[dict],
    reason: str,
    *,
    selected: tuple[str | None, str | None] | None,
) -> None:
    print(f"[AUTO-DETECT] reason={reason}")
    if selected is not None:
        print(f"  → selected: ptype={selected[1]!r}  param={selected[0]!r}")
    if not candidates:
        print("  (tidak ada kandidat)")
        return

    print(f"  candidates (sorted):")
    sel_ptype = selected[1] if selected else None
    for c in candidates[:10]:
        marker = "✓" if c["intent_key"] == sel_ptype else " "
        print(
            f"  {marker} {c['intent_key']:<32s} "
            f"score={c['score']:<5} "
            f"param={c['param']!r:<20s} "
            f"supports_param={c['supports_param']}"
        )
        print(f"      handler: {c['handler']}")
        print(f"      trigger: {c['trigger']!r} (dari {c['trigger_source']})")
    if len(candidates) > 10:
        print(f"  ... ({len(candidates) - 10} kandidat lain)")


def _render_auto_detect_failure(
    phrase: str,
    candidates: list[dict],
    reason: str,
) -> None:
    msgs = {
        "no_candidates": "Tidak ada kandidat cocok dengan struktur phrase.",
        "param_unsupported": (
            "Kandidat ditemukan, tetapi handler tidak menerima parameter. "
            "Hasil akan identik dengan versi tanpa parameter. Gunakan "
            "--equals untuk reference yang benar."
        ),
        "ambiguous": (
            "Beberapa kandidat berdekatan. Pilih salah satu via --equals."
        ),
    }
    _render_auto_detect(phrase, candidates, reason, selected=None)
    print(f"\n[FAIL] {msgs.get(reason, reason)}")
    if candidates:
        suggested = candidates[0]["intent_key"]
        print(f"\n  Sarankan gunakan --equals dengan phrase yang resolve ke "
              f"'{suggested}'.")
        print(f"  Contoh:")
        print(f"    python -m scripts.db.command_admin resolve \"<phrase>\"")
        print(f"    python -m scripts.db.command_admin add {phrase!r} \\")
        print(f"        --equals \"<phrase yang resolve ke {suggested}>\" --commit")


# ============================================================
# Subcommand: resolve
# ============================================================
def cmd_resolve(phrase: str) -> int:
    phrase = " ".join(str(phrase or "").split())
    if not phrase:
        print("[ERR] phrase wajib diisi")
        return 2
    resolved = _resolve_phrase(phrase)
    if resolved is None:
        print(f"[RESOLVE] {phrase!r} → tidak ada parameter_grammar yang match")
        return 0
    param, ptype = resolved
    spec = _registry().get_command(ptype) if ptype else None
    handler = (
        f"{spec.handler_class}::{spec.handler_method}"
        if spec else "**NO HANDLER**"
    )
    print(f"[RESOLVE] {phrase!r}")
    print(f"  parameter      : {param!r}")
    print(f"  parameter_type : {ptype!r}")
    print(f"  handler        : {handler}")
    print(f"  has_handler    : {_ptype_has_handler(ptype) if ptype else False}")
    return 0


# ============================================================
# Subcommand: add / update (shared)
# ============================================================
def cmd_add_or_update(
    phrase: str,
    ref: str | None,
    *,
    commit: bool,
    replace_mode: bool,
    force: bool,
    priority_override: int | None,
    pattern_override: str | None,
    auto_detect: bool = False,
) -> int:
    phrase = " ".join(str(phrase or "").split())
    ref = " ".join(str(ref or "").split()) if ref else None

    if not phrase:
        print("[ERR] phrase wajib diisi")
        return 2
    if auto_detect and ref:
        print("[ERR] --equals dan --auto-detect tidak boleh bersamaan.")
        return 2
    if not auto_detect and not ref:
        print("[ERR] Butuh --equals ATAU --auto-detect.")
        return 2

    # ---------- Resolve target first ----------
    tgt_resolved = _resolve_phrase(phrase)
    tgt_ok = (
        tgt_resolved is not None
        and tgt_resolved[1] is not None
        and _ptype_has_handler(tgt_resolved[1])
    )

    # ---------- Resolve reference ----------
    ref_param: str | None = None
    ref_ptype: str | None = None

    if auto_detect:
        if tgt_ok:
            print(f"[NO-OP] {phrase!r} sudah resolve ke {tgt_resolved!r} "
                  f"(handler aktif).")
            return 0
        param, ptype, candidates, reason = _auto_detect_ref(phrase)
        if param is None or ptype is None:
            _render_auto_detect_failure(phrase, candidates, reason)
            return 2
        _render_auto_detect(
            phrase, candidates, reason, selected=(param, ptype),
        )
        ref_param, ref_ptype = param, ptype
    else:
        ref_resolved = _resolve_phrase(ref)
        if ref_resolved is None:
            print(f"[ERR] Reference {ref!r} tidak resolve ke parameter apapun.")
            return 2
        ref_param, ref_ptype = ref_resolved
        if tgt_resolved == ref_resolved:
            print(f"[NO-OP] {phrase!r} sudah resolve sama dengan {ref!r}.")
            print(f"        → {tgt_resolved!r}")
            return 0

    if not ref_ptype:
        print(f"[ERR] Reference ptype kosong.")
        return 2
    if not _ptype_has_handler(ref_ptype):
        print(f"[ERR] parameter_type {ref_ptype!r} tidak ada di "
              f"security.intent_command (handler hilang).")
        return 2

    # ---------- Bangun pattern ----------
    if pattern_override:
        pattern = _ensure_marker(pattern_override.strip())
        if not _pattern_compiles(pattern):
            print(f"[ERR] --pattern-override tidak valid (re.error).")
            return 2
        print(f"[OVERRIDE] pattern manual: {pattern}")
    else:
        pattern = _build_auto_pattern(phrase, ref_param or "")
        if pattern is None:
            print(f"[ERR] Tidak dapat membangun pattern otomatis untuk {phrase!r}.")
            print(f"      Kemungkinan: target tidak diakhiri {ref_param!r} "
                  f"atau prefix terlalu pendek.")
            return 2

    # ---------- Cek existing auto-pattern ----------
    existing = _find_auto_patterns(phrase)
    identical = [e for e in existing if e["pattern"] == pattern]
    conflicting = [e for e in existing if e["pattern"] != pattern]

    if identical and not conflicting:
        print(f"[NO-OP] Auto-pattern identik sudah ada "
              f"(grammar_id={identical[0]['grammar_id']}).")
        return 0

    if conflicting and not (replace_mode or force):
        print(f"[CONFLICT] Auto-pattern sudah ada untuk {phrase!r} dengan "
              f"pattern BERBEDA:")
        for c in conflicting:
            print(f"  grammar_id={c['grammar_id']} ptype={c['parameter_type']}")
            print(f"    {c['pattern']}")
        print(f"  Gunakan 'update' atau 'add --force' untuk replace.")
        return 2

    # ---------- Priority ----------
    if priority_override is not None:
        if priority_override < 1:
            print(f"[ERR] --priority harus >= 1.")
            return 2
        new_priority = int(priority_override)
    else:
        new_priority = max(_min_priority_for(ref_ptype) - 1, 1)

    # ---------- Preview ----------
    action = "REPLACE" if conflicting else "INSERT"
    print(f"[PREVIEW] {action}")
    print(f"  phrase         : {phrase!r}")
    print(f"  parameter_type : {ref_ptype!r}")
    print(f"  new_pattern    : {pattern}")
    print(f"  priority       : {new_priority}")
    if conflicting:
        print(f"  replace_ids    : {[c['grammar_id'] for c in conflicting]}")

    if not commit:
        print("[DRY-RUN] Tambahkan --commit untuk menulis.")
        return 0

    # ---------- Apply ----------
    with pg_engine.begin() as conn:
        to_delete = [c["grammar_id"] for c in conflicting] \
                  + [e["grammar_id"] for e in identical]
        if to_delete:
            conn.execute(text(
                "DELETE FROM security.parameter_grammar "
                "WHERE grammar_id = ANY(:ids)"
            ), {"ids": to_delete})
        conn.execute(text("""
            INSERT INTO security.parameter_grammar
                (parameter_type, pattern, priority, transform,
                 extract_group, is_active, language)
            VALUES (:pt, :pat, :prio, 'identity', 1, TRUE, 'id')
        """), {"pt": ref_ptype, "pat": pattern, "prio": new_priority})

    print(f"[OK] Applied ({action}).")
    try:
        from src.services.intent_registry import reset_registry
        reset_registry()
        log.info("IntentRegistry cache di-reset.")
    except Exception as e:  # noqa: BLE001
        log.warning("Reset cache gagal: %s", e)
    return 0


# ============================================================
# Subcommand: delete
# ============================================================
def cmd_delete(phrase: str, *, commit: bool) -> int:
    phrase = " ".join(str(phrase or "").split())
    if not phrase:
        print("[ERR] phrase wajib diisi")
        return 2

    matches = _find_auto_patterns_exact(phrase)
    if not matches:
        print(f"[NO-OP] Tidak ada auto-pattern untuk {phrase!r}.")
        return 0

    print(f"[PREVIEW] DELETE {phrase!r}")
    for m in matches:
        print(f"  gid={m['grammar_id']} ptype={m['parameter_type']}")
        print(f"    {m['pattern']}")

    if not commit:
        print("[DRY-RUN] Tambahkan --commit untuk menulis.")
        return 0

    with pg_engine.begin() as conn:
        conn.execute(text(
            "DELETE FROM security.parameter_grammar "
            "WHERE grammar_id = ANY(:ids)"
        ), {"ids": [m["grammar_id"] for m in matches]})

    print(f"[OK] Deleted {len(matches)} auto-pattern(s).")
    try:
        from src.services.intent_registry import reset_registry
        reset_registry()
    except Exception:  # noqa: BLE001
        pass
    return 0


# ============================================================
# Subcommand: list
# ============================================================
def cmd_list(ptype: str | None, include_manual: bool) -> int:
    sql = (
        "SELECT grammar_id, parameter_type, pattern, priority, "
        "       transform, extract_group, is_active, created_at "
        "FROM security.parameter_grammar "
        "WHERE is_active = TRUE"
    )
    params: dict = {}
    if ptype:
        sql += " AND parameter_type = :pt"
        params["pt"] = ptype
    if not include_manual:
        sql += " AND position(:_marker in pattern) > 0"
        params["_marker"] = _AUTO_MARKER
    sql += " ORDER BY parameter_type, priority, grammar_id"

    with pg_engine.connect() as conn:
        rows = conn.execute(text(sql), params).fetchall()

    if not rows:
        print("[LIST] (kosong)")
        return 0

    print(f"[LIST] {len(rows)} pattern(s) — "
          f"{'ALL' if include_manual else 'auto only'}"
          f"{f' (ptype={ptype!r})' if ptype else ''}")
    print("-" * 80)
    for r in rows:
        m = r._mapping
        auto = "AUTO" if _AUTO_MARKER in str(m["pattern"]) else "MANUAL"
        print(f"  [{auto:6s}] gid={m['grammar_id']:<5d} "
              f"ptype={m['parameter_type']:<24s} prio={m['priority']:<4d}")
        print(f"           {m['pattern']}")
    return 0


# ============================================================
# Subcommand: catalog
# ============================================================
def _catalog_build() -> dict[str, Any]:
    reg = _registry()

    ptypes_to_patterns: dict[str, list[str]] = defaultdict(list)
    with pg_engine.connect() as conn:
        for r in conn.execute(text(
            "SELECT parameter_type, pattern "
            "FROM security.parameter_grammar "
            "WHERE is_active = TRUE "
            "ORDER BY parameter_type, priority, grammar_id"
        )).fetchall():
            ptypes_to_patterns[str(r[0])].append(str(r[1]))

    syn_rows: list[tuple[str, str]] = []
    with pg_engine.connect() as conn:
        for r in conn.execute(text(
            "SELECT phrase, canonical_intent FROM security.intent_synonym "
            "WHERE is_active = TRUE ORDER BY canonical_intent, priority"
        )).fetchall():
            syn_rows.append((str(r[0]), str(r[1])))

    trig_rows: list[tuple[str, list[str]]] = []
    with pg_engine.connect() as conn:
        for r in conn.execute(text(
            "SELECT keyword, intent_keys FROM security.intent_trigger "
            "WHERE is_active = TRUE ORDER BY priority, keyword"
        )).fetchall():
            trig_rows.append((str(r[0]), list(r[1] or [])))

    reach: dict[str, dict[str, list[str]]] = defaultdict(
        lambda: {"param": [], "syn": [], "trigger": []}
    )
    for ptype in ptypes_to_patterns:
        spec = reg.get_command(ptype)
        if spec is not None:
            reach[spec.intent_key]["param"].append(ptype)
    for phrase, canonical in syn_rows:
        spec = reg.get_command(canonical)
        if spec is not None:
            reach[spec.intent_key]["syn"].append(phrase)
    for keyword, labels in trig_rows:
        for label in labels:
            spec = reg.get_command(label)
            if spec is not None:
                reach[spec.intent_key]["trigger"].append(keyword)

    buckets: dict[str, list[dict]] = {
        "executable": [], "unreachable": [],
        "unsafe": [], "no_handler": [],
    }
    for intent_info in reg.all_intents():
        cmd = reg.get_command(intent_info.intent_key)
        r = dict(reach.get(
            intent_info.intent_key,
            {"param": [], "syn": [], "trigger": []},
        ))
        if cmd is None:
            buckets["no_handler"].append({
                "intent": intent_info, "cmd": None, "reach": r,
            })
            continue
        ok, reason = _handler_is_safe(cmd.handler_class, cmd.handler_method)
        if not ok:
            buckets["unsafe"].append({
                "intent": intent_info, "cmd": cmd,
                "reach": r, "reason": reason,
            })
            continue
        has_path = bool(r["param"] or r["syn"] or r["trigger"])
        if intent_info.claude_schema:
            has_path = True
        if not has_path:
            buckets["unreachable"].append({
                "intent": intent_info, "cmd": cmd, "reach": r,
                "reason": "tidak ada jalur entry (grammar/synonym/"
                          "trigger/claude_schema)",
            })
            continue
        buckets["executable"].append({
            "intent": intent_info, "cmd": cmd, "reach": r,
        })

    return {
        "buckets": buckets,
        "ptypes_to_patterns": dict(ptypes_to_patterns),
    }


def _catalog_to_json(data: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict
    out: dict[str, Any] = {
        "counts": {k: len(v) for k, v in data["buckets"].items()},
        "buckets": {},
        "ptypes_to_patterns": data["ptypes_to_patterns"],
    }
    for k, items in data["buckets"].items():
        out["buckets"][k] = []
        for item in items:
            row = {
                "intent": asdict(item["intent"]),
                "cmd": asdict(item["cmd"]) if item["cmd"] else None,
                "reach": item["reach"],
            }
            if "reason" in item:
                row["reason"] = item["reason"]
            out["buckets"][k].append(row)
    return out


def _render_catalog_item(item, bucket_key, ptypes_to_patterns, verbose):
    info = item["intent"]
    cmd = item["cmd"]
    reach = item["reach"]
    print(f"\n  {info.intent_key}")
    print(f"    schema   : {info.claude_schema or '—'}")
    if cmd is not None:
        print(f"    handler  : {cmd.handler_class}::{cmd.handler_method}")
        print(f"    perm     : {cmd.permission_code or '—'}")
    else:
        print(f"    handler  : (tidak ada intent_command)")
    if reach["param"]:
        ptypes = sorted(set(reach["param"]))
        print(f"    param    : {len(ptypes)} ptype → {ptypes}")
        if verbose:
            for pt in ptypes:
                pats = ptypes_to_patterns.get(pt, [])
                print(f"      {pt} ({len(pats)} pattern):")
                for p in pats[:3]:
                    print(f"        {p}")
                if len(pats) > 3:
                    print(f"        ... ({len(pats) - 3} pattern lagi)")
    if reach["syn"]:
        sample = reach["syn"][:5]
        more = "..." if len(reach["syn"]) > 5 else ""
        print(f"    synonym  : {len(reach['syn'])} phrase → {sample}{more}")
    if reach["trigger"]:
        sample = reach["trigger"][:5]
        print(f"    trigger  : {len(reach['trigger'])} keyword → {sample}")
    if not reach["param"] and not reach["syn"] and not reach["trigger"]:
        print(f"    reach    : (tidak ada jalur entry)")
    if bucket_key != "executable" and item.get("reason"):
        print(f"    reason   : {item['reason']}")


def _render_catalog(data, *, verbose, intent_key_filter):
    buckets = data["buckets"]
    ptypes_to_patterns = data["ptypes_to_patterns"]
    total = sum(len(v) for v in buckets.values())
    print(f"CATALOG — {total} intent aktif "
          f"(executable={len(buckets['executable'])}, "
          f"unreachable={len(buckets['unreachable'])}, "
          f"unsafe={len(buckets['unsafe'])}, "
          f"no_handler={len(buckets['no_handler'])})")
    print("=" * 80)

    sections = [
        ("executable",  "✅ EXECUTABLE"),
        ("unreachable", "⚠️  UNREACHABLE"),
        ("unsafe",      "❌ UNSAFE"),
        ("no_handler",  "⚠️  NO_HANDLER"),
    ]
    found_any = False
    for bucket_key, title in sections:
        items = buckets[bucket_key]
        if intent_key_filter:
            items = [x for x in items
                     if x["intent"].intent_key == intent_key_filter]
        if not items:
            continue
        found_any = True
        print(f"\n{title} ({len(items)})")
        print("-" * 80)
        for item in items:
            _render_catalog_item(
                item, bucket_key, ptypes_to_patterns, verbose,
            )
    if intent_key_filter and not found_any:
        print(f"\n[ERR] intent_key {intent_key_filter!r} tidak ditemukan.")


def cmd_catalog(
    *, verbose: bool = False, as_json: bool = False,
    status: str | None = None, intent_key: str | None = None,
    gaps_only: bool = False,
) -> int:
    data = _catalog_build()
    if as_json:
        print(json.dumps(_catalog_to_json(data), indent=2, default=str))
        return 0
    if status and status != "all" and status not in data["buckets"]:
        print("[ERR] --status harus executable|unreachable|unsafe|no_handler|all")
        return 2
    if status and status != "all":
        filtered = {status: data["buckets"][status]}
    elif gaps_only:
        filtered = {
            "unreachable": data["buckets"]["unreachable"],
            "unsafe":      data["buckets"]["unsafe"],
            "no_handler":  data["buckets"]["no_handler"],
        }
    else:
        filtered = data["buckets"]
    _render_catalog(
        {"buckets": filtered,
         "ptypes_to_patterns": data["ptypes_to_patterns"]},
        verbose=verbose, intent_key_filter=intent_key,
    )
    return 0


# ============================================================
# Subcommand: verify
# ============================================================
def cmd_verify() -> int:
    reg = _registry()
    health = reg.health()
    print("[VERIFY]")
    print(f"  db_ok       : {health.get('db_ok')}")
    print(f"  counts      : {health.get('counts')}")

    fail = 0
    with pg_engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT grammar_id, parameter_type, pattern "
            "FROM security.parameter_grammar "
            "WHERE is_active = TRUE "
            "  AND position(:_marker in pattern) > 0"
        ), {"_marker": _AUTO_MARKER}).fetchall()

    seen: set[tuple[str, str]] = set()
    for r in rows:
        gid, ptype, pattern = int(r[0]), str(r[1]), str(r[2])
        if not _pattern_compiles(pattern):
            print(f"  [FAIL compile] gid={gid} ptype={ptype}")
            fail += 1
        if not _ptype_has_handler(ptype):
            print(f"  [FAIL handler] gid={gid} ptype={ptype}")
            fail += 1
        key = (ptype, pattern)
        if key in seen:
            print(f"  [FAIL dup] gid={gid} ptype={ptype}")
            fail += 1
        seen.add(key)

    if fail:
        print(f"\n[VERIFY] {fail} kegagalan.")
        return 1
    print(f"\n[VERIFY] OK — {len(rows)} auto-pattern valid.")
    return 0


# ============================================================
# Main
# ============================================================
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="command_admin",
        description="CRUD + catalog + auto-detect perintah (DB-only, idempotent).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Contoh:\n"
            '  python -m scripts.db.command_admin resolve "laporan invoice pak ovral"\n'
            '  python -m scripts.db.command_admin add "laporan tagihan pak ovral" '
            '--equals "laporan invoice pak ovral" --commit\n'
            '  python -m scripts.db.command_admin add "laporan faktur pak ovral" '
            '--auto-detect\n'
            '  python -m scripts.db.command_admin add "laporan faktur pak ovral" '
            '--auto-detect --commit\n'
            '  python -m scripts.db.command_admin delete "laporan tagihan pak ovral" --commit\n'
            '  python -m scripts.db.command_admin list\n'
            '  python -m scripts.db.command_admin catalog --gaps\n'
            '  python -m scripts.db.command_admin verify\n'
        ),
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    # --- resolve ---
    sp = sub.add_parser("resolve", help="Lihat resolution (read-only).")
    sp.add_argument("phrase")
    sp.set_defaults(func=lambda a: cmd_resolve(a.phrase))

    # --- add ---
    sp = sub.add_parser("add", help="Tambah perintah baru (dry-run default).")
    sp.add_argument("phrase")
    sp.add_argument("--equals", dest="ref", default=None,
                    help="Reference phrase (mutually exclusive dgn --auto-detect).")
    sp.add_argument("--auto-detect", action="store_true",
                    help="Deteksi reference otomatis via token overlap.")
    sp.add_argument("--commit", action="store_true")
    sp.add_argument("--force", action="store_true")
    sp.add_argument("--priority", type=int, default=None)
    sp.add_argument("--pattern-override", default=None)
    sp.set_defaults(func=lambda a: cmd_add_or_update(
        a.phrase, a.ref,
        commit=a.commit, replace_mode=False, force=a.force,
        priority_override=a.priority,
        pattern_override=a.pattern_override,
        auto_detect=a.auto_detect,
    ))

    # --- update ---
    sp = sub.add_parser("update", help="Ubah perintah (dry-run default).")
    sp.add_argument("phrase")
    sp.add_argument("--equals", dest="ref", default=None)
    sp.add_argument("--auto-detect", action="store_true")
    sp.add_argument("--commit", action="store_true")
    sp.add_argument("--priority", type=int, default=None)
    sp.add_argument("--pattern-override", default=None)
    sp.set_defaults(func=lambda a: cmd_add_or_update(
        a.phrase, a.ref,
        commit=a.commit, replace_mode=True, force=False,
        priority_override=a.priority,
        pattern_override=a.pattern_override,
        auto_detect=a.auto_detect,
    ))

    # --- delete ---
    sp = sub.add_parser("delete", help="Hapus auto-pattern (dry-run default).")
    sp.add_argument("phrase")
    sp.add_argument("--commit", action="store_true")
    sp.set_defaults(func=lambda a: cmd_delete(a.phrase, commit=a.commit))

    # --- list ---
    sp = sub.add_parser("list", help="List raw parameter_grammar.")
    sp.add_argument("--ptype", default=None)
    sp.add_argument("--include-manual", action="store_true")
    sp.set_defaults(func=lambda a: cmd_list(a.ptype, a.include_manual))

    # --- catalog (alias: commands) ---
    sp = sub.add_parser("catalog", aliases=["commands"],
                        help="Katalog perintah end-to-end.")
    sp.add_argument("--verbose", "-v", action="store_true")
    sp.add_argument("--json", dest="as_json", action="store_true")
    sp.add_argument("--status", default=None,
                    choices=["executable", "unreachable",
                             "unsafe", "no_handler", "all"])
    sp.add_argument("--intent-key", default=None)
    sp.add_argument("--gaps", action="store_true")
    sp.set_defaults(func=lambda a: cmd_catalog(
        verbose=a.verbose, as_json=a.as_json,
        status=a.status, intent_key=a.intent_key, gaps_only=a.gaps,
    ))

    # --- verify ---
    sub.add_parser("verify", help="Verifikasi konsistensi auto-pattern")\
       .set_defaults(func=lambda a: cmd_verify())

    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())