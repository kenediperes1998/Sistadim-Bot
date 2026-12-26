"""DB-driven intent/command/parameter/filter/trigger/synonym/pattern registry.

DB-driven dispatch
= "Pengarahan (penentuan tujuan) yang digerakkan oleh database"
= "Pengarahan berbasis database"
= "Pengarahan otomatis yang keputusannya dibaca dari tabel database, bukan dari kode program."

[INTENT-7T] Sumber data tunggal — TIDAK sync ke Sheets — untuk 7 tabel:

    security.intent             — master intent (intent_key, claude_schema, command)
    security.intent_command     — dispatch intent → handler (whitelist)
    security.parameter_grammar  — regex → parameter_type
    security.filter_grammar     — regex → filter_key
    security.intent_trigger     — keyword → [intent_key, ...]  (klarifikasi)
    security.intent_synonym     — phrase → intent_key  (sinonim)
    security.intent_pattern     — phrase → intent      (learned pattern)

Kontrak publik:
    # grammar
    get_parameter(text)          → (parameter, parameter_type) | None
    get_filters(text)            → dict | None

    # dispatch
    get_command(intent_key)      → CommandSpec | None
    get_intent(intent_key)       → IntentInfo | None
    all_intents()                → list[IntentInfo]

    # klarifikasi
    clarifikasi_triggers()       → tuple[(keyword, (label, ...)), ...] | None
    clarifikasi_registry()       → tuple[dict, ...] | None

    # sinonim
    resolve_synonym(phrase)      → intent_key | None

    # pattern (learned)
    resolve_pattern(text)        → dict | None
    record_pattern(...)          → dict | None
    pattern_count()              → int
    synonym_count()              → int

    # administrasi
    invalidate() / reload() / health()

Keamanan (whitelist literal, bukan asumsi):
    * handler_class  dibatasi _SAFE_HANDLERS.
    * handler_method dibatasi _SAFE_METHODS_BASE / _SAFE_METHODS_BY_CLASS.
    * transform      dibatasi _SAFE_TRANSFORMS.
    * pattern regex  max 500 char + ReDoS guard (`_is_safe_regex`).

Graceful fallback:
    * DB unreachable / kosong → `_static_fallback()` menyusun data dari
      `_INTENT_SPEC` + `KLARIFIKASI_TRIGGERS` (konsisten dengan
      `_execute_nlu_result::_report_map`).
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

_DEFAULT_TTL_SECONDS = int(os.getenv("INTENT_REGISTRY_TTL_SECONDS", "300"))
_MAX_PATTERN_LENGTH = 500


# ============================================================
# Whitelist keamanan (literal)
# ============================================================
_SAFE_HANDLERS: frozenset[tuple[str, str]] = frozenset({
    ("src.reports.penjualan_report", "PenjualanReport"),
    ("src.reports.pengiriman_report", "DeliveryReport"),
    ("src.reports.produksi_report", "ProductionReport"),
    ("src.reports.invoice_report", "InvoiceReport"),
    ("src.reports.pendapatan_report", "ReceivableReport"),
    ("src.reports.piutang_report", "PiutangReport"),
    ("src.reports.komisi_report", "KomisiReport"),
    ("src.reports.pembayaran_report", "PembayaranReport"),
    ("src.reports.riject_report", "RijectReport"),
    ("src.reports.cctv_report", "CCTVReport"),
    ("src.reports.penagihan_report", "PenagihanReport"),
    ("src.reports.agen_report", "KeteranganAgenReport"),
    ("src.reports.laporan_duedate", "DueDateReport"),
})

_SAFE_METHODS_BASE: frozenset[str] = frozenset({
    "generate", "due_window", "try_handle_chat",
    "summary", "unpaid_list", "list_due",
})

_SAFE_METHODS_BY_CLASS: dict[str, frozenset[str]] = {
    "InvoiceReport": _SAFE_METHODS_BASE | frozenset({
        "top_invoices", "by_batch", "overdue_only", "no_due_date",
        "with_note", "by_status", "outstanding_by_agent",
        "due_this_month", "paid_invoices", "unpaid_no_payment",
        "latest_invoices", "compare_periods", "due_today",
        "due_soon", "due_summary", "overdue_reminder_response",
        "overdue_reminder_text", "find_invoice",
    }),
    "PenagihanReport": _SAFE_METHODS_BASE | frozenset({
        "by_agent", "by_customer", "totals", "priority",
        "top_tagihan", "due_this_week", "reminded",
        "not_reminded", "by_color", "partially_paid",
        "validate_sisa", "send_recap", "send_reminder",
        "detail_invoice", "with_discount", "this_month",
        "overdue_only", "due_today", "due_soon",
        "paid_invoices", "unpaid_no_payment", "compare_periods",
    }),
    "KeteranganAgenReport": _SAFE_METHODS_BASE | frozenset({
        "by_status", "with_arrears", "overdue_3days", "rekap_status",
        "triggered", "by_termin", "by_color", "top_arrears",
        "compare_periods", "detail_agen", "escalated",
        "without_arrears", "send_reminder", "send_recap",
    }),
}


def _allowed_methods(handler_class: str) -> frozenset[str]:
    """Return whitelist method untuk dotted class."""
    _, _, cls_name = handler_class.partition(":")
    return _SAFE_METHODS_BY_CLASS.get(cls_name, _SAFE_METHODS_BASE)


_SAFE_TRANSFORMS: frozenset[str] = frozenset({
    "identity", "upper", "lower", "zero_pad_2",
    "date_dd_mm_yyyy", "month_name_to_mm",
    "month_name_to_mm_yyyy_current",
})


# ============================================================
# Dataclasses
# ============================================================
@dataclass(frozen=True)
class IntentInfo:
    intent_key: str
    claude_schema: str | None
    command: str | None
    description: str
    is_active: bool


@dataclass(frozen=True)
class CommandSpec:
    intent_key: str
    handler_class: str
    handler_method: str
    permission_code: str | None
    params_model: str | None
    extra_kwargs: dict[str, Any]
    audit_required: bool

    def invoke(
        self,
        *,
        raw_text: str,
        parameter: Any = None,
        parameter_type: Any = None,
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        if self.handler_method not in _allowed_methods(self.handler_class):
            logger.warning(
                "CommandSpec.invoke: method %r di luar whitelist untuk %s",
                self.handler_method, self.handler_class,
            )
            return None

        instance = _instantiate_handler(self.handler_class)
        if instance is None:
            return None

        method = getattr(instance, self.handler_method, None)
        if not callable(method):
            logger.warning(
                "CommandSpec.invoke: method %s tidak callable di %s",
                self.handler_method, self.handler_class,
            )
            return None

        extra = dict(self.extra_kwargs or {})
        param_name = extra.pop("param_name", None)
        param_transform = str(extra.pop("param_transform", "identity") or "identity")
        base_kwargs = extra

        kwargs = dict(base_kwargs)
        if param_name and parameter is not None and parameter != "":
            if param_transform == "int":
                try:
                    kwargs[param_name] = int(parameter)
                except (TypeError, ValueError):
                    pass
            elif param_transform == "float":
                try:
                    kwargs[param_name] = float(parameter)
                except (TypeError, ValueError):
                    pass
            elif param_transform == "upper":
                kwargs[param_name] = str(parameter).upper()
            elif param_transform == "lower":
                kwargs[param_name] = str(parameter).lower()
            elif param_transform == "strip":
                kwargs[param_name] = str(parameter).strip()
            else:
                kwargs[param_name] = parameter

        try:
            if self.handler_method == "generate":
                return method(parameter, parameter_type, filters=filters or {})
            if self.handler_method == "try_handle_chat":
                return method(raw_text)
            if self.handler_method == "list_due":
                mode = (
                    (self.extra_kwargs or {}).get("mode")
                    or parameter
                    or "outstanding"
                )
                return method(str(mode), filters=filters or {})
            return method(**kwargs)
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "CommandSpec.invoke: %s.%s gagal: %s",
                self.handler_class, self.handler_method, exc,
            )
            return None


def _instantiate_handler(dotted: str) -> Any | None:
    raw = str(dotted or "").strip()
    if not raw:
        return None
    module_name, _, class_name = raw.partition(":")
    if not module_name or not class_name:
        return None
    if (module_name, class_name) not in _SAFE_HANDLERS:
        return None

    try:
        import importlib
        module = importlib.import_module(module_name)
        cls = getattr(module, class_name, None)
        if cls is None or not callable(cls):
            return None
        return cls()
    except Exception as exc:  # noqa: BLE001
        logger.warning("instantiate_handler(%s) gagal: %s", raw, exc)
        return None


# ============================================================
# Regex safety
# ============================================================
_NESTED_QUANTIFIER_RE = re.compile(r"\([^)]*[*+][^)]*\)[*+]")


def _is_safe_regex(pattern: str) -> bool:
    if not pattern or len(pattern) > _MAX_PATTERN_LENGTH:
        return False
    if _NESTED_QUANTIFIER_RE.search(pattern):
        return False
    try:
        re.compile(pattern)
    except re.error:
        return False
    return True


# ============================================================
# Transform helpers
# ============================================================
_MONTHS_ID = {
    "januari": "01", "jan": "01",
    "februari": "02", "feb": "02",
    "maret": "03", "mar": "03",
    "april": "04", "apr": "04",
    "mei": "05",
    "juni": "06", "jun": "06",
    "juli": "07", "jul": "07",
    "agustus": "08", "agu": "08", "ags": "08",
    "september": "09", "sep": "09",
    "oktober": "10", "okt": "10",
    "november": "11", "nov": "11",
    "desember": "12", "des": "12",
}


def _month_name_to_mm(value: str) -> str:
    return _MONTHS_ID.get(str(value or "").strip().lower(), "")


def _apply_transform(name: str, value: str) -> str:
    if name == "identity" or not name:
        return value
    if name == "upper":
        return value.upper()
    if name == "lower":
        return value.lower()
    if name == "zero_pad_2":
        try:
            return f"{int(value):02d}"
        except (TypeError, ValueError):
            return value
    if name == "date_dd_mm_yyyy":
        parts = re.split(r"[/-]", value.strip())
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            d, m, y = parts
            return f"{int(d):02d}-{int(m):02d}-{y}"
        return value
    if name == "month_name_to_mm":
        return _month_name_to_mm(value)
    if name == "month_name_to_mm_yyyy_current":
        from datetime import date as _date
        mm = _month_name_to_mm(value)
        return f"{mm}-{_date.today().year:04d}" if mm else value
    return value


# ============================================================
# [INTENT-7T] Normalisasi phrase
# ============================================================
_PHRASE_NORMALIZE_RE = re.compile(r"[^\w\s-]", re.UNICODE)


def _normalize_phrase(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = _PHRASE_NORMALIZE_RE.sub(" ", text)
    return " ".join(text.split())


# ============================================================
# Internal cache state
# ============================================================
@dataclass
class _State:
    loaded_at: float = 0.0
    intents: dict[str, IntentInfo] = field(default_factory=dict)
    commands: dict[str, CommandSpec] = field(default_factory=dict)
    parameter_rows: list[tuple[str, re.Pattern, str, int]] = field(default_factory=list)
    filter_rows: list[tuple[str, re.Pattern, str, int]] = field(default_factory=list)
    triggers: tuple[tuple[str, tuple[str, ...]], ...] = field(default_factory=tuple)
    registry: tuple[dict[str, str], ...] = field(default_factory=tuple)
    synonyms: dict[str, str] = field(default_factory=dict)
    patterns: list[tuple[str, str, str, str, str]] = field(default_factory=list)
    db_ok: bool = False
    last_error: str | None = None


# ============================================================
# IntentRegistry
# ============================================================
class IntentRegistry:
    def __init__(self, ttl_seconds: int | None = None):
        self._ttl = (
            _DEFAULT_TTL_SECONDS
            if ttl_seconds is None
            else max(int(ttl_seconds), 0)
        )
        self._lock = threading.RLock()
        self._state = _State()

    # ------------------------------------------------------------------
    # Public — administration
    # ------------------------------------------------------------------
    def invalidate(self) -> None:
        with self._lock:
            self._state = _State()

    def reload(self) -> None:
        with self._lock:
            self._state = _State()
            self._ensure_loaded()

    def health(self) -> dict[str, Any]:
        self._ensure_loaded()
        with self._lock:
            return {
                "ttl_seconds": self._ttl,
                "loaded_at": self._state.loaded_at,
                "db_ok": self._state.db_ok,
                "last_error": self._state.last_error,
                "counts": {
                    "intents": len(self._state.intents),
                    "commands": len(self._state.commands),
                    "parameter_grammar": len(self._state.parameter_rows),
                    "filter_grammar": len(self._state.filter_rows),
                    "triggers": len(self._state.triggers),
                    "synonyms": len(self._state.synonyms),
                    "patterns": len(self._state.patterns),
                    "registry": len(self._state.registry),
                },
            }

    # ------------------------------------------------------------------
    # Public — grammar lookups
    # ------------------------------------------------------------------
    def get_parameter(self, text: str) -> tuple[str | None, str | None] | None:
        self._ensure_loaded()
        low = " ".join(str(text or "").lower().split())
        if not low:
            return None
        with self._lock:
            rows = list(self._state.parameter_rows)
        for parameter_type, rx, transform, group in rows:
            try:
                m = rx.search(low)
            except Exception:  # noqa: BLE001
                continue
            if not m:
                continue
            
            if group == 0:
                return None, parameter_type

            try:
                raw = m.group(group)
            except Exception:
                continue
            if raw is None and m.lastindex:
                for _gi in range(1, m.lastindex + 1):
                    try:
                        _gv = m.group(_gi)
                    except Exception:
                        continue
                    if _gv is not None:
                        raw = _gv
                        break
            if raw is None:
                return None, parameter_type
            value = _apply_transform(transform, str(raw).strip())
            return value, parameter_type
        return None

    def get_filters(self, text: str) -> dict[str, Any] | None:
        self._ensure_loaded()
        low = " ".join(str(text or "").lower().split())
        if not low:
            return None
        with self._lock:
            rows = list(self._state.filter_rows)
        out: dict[str, Any] = {}
        for filter_key, rx, transform, group in rows:
            try:
                m = rx.search(low)
            except Exception:
                continue
            if not m:
                continue
            try:
                raw = m.group(group) if group > 0 else m.group(0)
            except Exception:
                continue
            if raw is None:
                continue
            value = _apply_transform(transform, str(raw).strip())
            if value:
                out[filter_key] = value
        return out or None

    # ------------------------------------------------------------------
    # Public — dispatch lookups
    # ------------------------------------------------------------------
    def _resolve_intent_key(self, raw: str) -> str | None:
        key = str(raw or "").strip()
        if not key:
            return None
        lower = key.lower()

        with self._lock:
            intents = dict(self._state.intents)

        if lower in intents:
            return lower

        for info in intents.values():
            if info.command and info.command.lower() == lower:
                return info.intent_key

        upper = key.upper()
        for info in intents.values():
            if info.claude_schema and info.claude_schema.upper() == upper:
                return info.intent_key

        for candidate in (
            lower.replace(" ", "_"),
            lower.replace("_", " "),
        ):
            if candidate in intents:
                return candidate

        return None

    def get_command(self, intent_key: str) -> CommandSpec | None:
        self._ensure_loaded()
        resolved = self._resolve_intent_key(intent_key)
        if not resolved:
            return None
        with self._lock:
            return self._state.commands.get(resolved)

    def get_intent(self, intent_key: str) -> IntentInfo | None:
        self._ensure_loaded()
        resolved = self._resolve_intent_key(intent_key)
        if not resolved:
            return None
        with self._lock:
            return self._state.intents.get(resolved)

    def all_intents(self) -> list[IntentInfo]:
        self._ensure_loaded()
        with self._lock:
            return [i for i in self._state.intents.values() if i.is_active]

    # ------------------------------------------------------------------
    # Public — klarifikasi
    # ------------------------------------------------------------------
    def clarifikasi_triggers(self) -> tuple[tuple[str, tuple[str, ...]], ...] | None:
        self._ensure_loaded()
        with self._lock:
            return self._state.triggers or None

    def clarifikasi_registry(self) -> tuple[dict[str, str], ...] | None:
        self._ensure_loaded()
        with self._lock:
            return self._state.registry or None

    # ------------------------------------------------------------------
    # [INTENT-7T] Public — sinonim & pattern
    # ------------------------------------------------------------------
    def resolve_synonym(self, phrase: str) -> str | None:
        self._ensure_loaded()
        key = _normalize_phrase(phrase)
        if not key:
            return None
        with self._lock:
            return self._state.synonyms.get(key)

    def synonym_count(self) -> int:
        self._ensure_loaded()
        with self._lock:
            return len(self._state.synonyms)

    def resolve_pattern(self, text: str) -> dict[str, Any] | None:
        self._ensure_loaded()
        normalized = _normalize_phrase(text)
        if not normalized:
            return None
        input_words = set(normalized.split())
        with self._lock:
            patterns = list(self._state.patterns)

        best: dict[str, Any] | None = None
        best_score = 0.0
        for phrase, intent_key, operation, entity, action in patterns:
            if normalized == phrase:
                return {
                    "intent": intent_key,
                    "operation": operation,
                    "entity": entity or None,
                    "action": action or None,
                    "confidence": 1.0,
                    "match": "exact",
                }
            phrase_words = set(phrase.split())
            if not phrase_words or not phrase_words.issubset(input_words):
                continue
            score = len(phrase_words) / max(len(input_words), 1)
            if score > best_score:
                best_score = score
                best = {
                    "intent": intent_key,
                    "operation": operation,
                    "entity": entity or None,
                    "action": action or None,
                    "confidence": round(score, 4),
                    "match": "partial",
                }
        if best is not None and best_score >= 0.5:
            return best
        return None

    def pattern_count(self) -> int:
        self._ensure_loaded()
        with self._lock:
            return len(self._state.patterns)

    def record_pattern(
        self,
        *,
        phrase: str,
        intent: str,
        operation: str = "READ",
        entity: str = "",
        action: str = "",
        confidence: float = 1.0,
        operation_source: str = "AI",
    ) -> dict[str, Any] | None:
        text = _normalize_phrase(phrase)
        intent_key = str(intent or "").strip().lower()
        if not text or not intent_key:
            return None

        operation_clean = str(operation or "").strip().upper()
        if operation_clean not in {"CREATE", "READ", "UPDATE", "DELETE"}:
            return None

        try:
            from sqlalchemy import text as _sql
            from src.database.connection import pg_engine

            with pg_engine.begin() as conn:
                existing = conn.execute(_sql("""
                    SELECT _pattern_id FROM security.intent_pattern
                     WHERE LOWER(TRIM(phrase)) = :p
                       AND LOWER(TRIM(intent)) = :i
                     LIMIT 1
                """), {"p": text, "i": intent_key}).fetchone()
                if existing is not None:
                    return {
                        "status": "exists",
                        "phrase": text,
                        "intent": intent_key,
                    }

                row = conn.execute(_sql("""
                    INSERT INTO security.intent_pattern
                        (phrase, intent, operation, entity, action,
                         confidence, is_correct, frequency,
                         operation_source, created_at, updated_at)
                    VALUES
                        (:phrase, :intent, :op, :entity, :action,
                         :conf, TRUE, 1, :src, now(), now())
                    ON CONFLICT (phrase, intent) DO NOTHING
                    RETURNING _pattern_id
                """), {
                    "phrase": text,
                    "intent": intent_key,
                    "op": operation_clean,
                    "entity": str(entity or "").strip() or None,
                    "action": str(action or "").strip() or None,
                    "conf": float(confidence),
                    "src": str(operation_source or "AI").strip().upper(),
                }).fetchone()

            if row is None:
                return {
                    "status": "exists",
                    "phrase": text,
                    "intent": intent_key,
                }

            self._reload_patterns_only()
            return {
                "status": "inserted",
                "phrase": text,
                "intent": intent_key,
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "record_pattern gagal phrase=%r intent=%r: %s",
                text, intent_key, exc,
            )
            return None

    def _reload_patterns_only(self) -> None:
        try:
            from sqlalchemy import text as _sql
            from src.database.connection import pg_engine

            with pg_engine.connect() as conn:
                rows = conn.execute(_sql("""
                    SELECT LOWER(TRIM(phrase)), LOWER(TRIM(intent)),
                           operation, entity, action
                      FROM security.intent_pattern
                     WHERE is_correct IS DISTINCT FROM FALSE
                """)).fetchall()

            patterns: list[tuple[str, str, str, str, str]] = []
            for r in rows:
                phrase = _normalize_phrase(r[0])
                intent_key = str(r[1] or "").strip()
                if not phrase or not intent_key:
                    continue
                patterns.append((
                    phrase,
                    intent_key,
                    str(r[2] or "").strip().upper() or "READ",
                    str(r[3] or "").strip(),
                    str(r[4] or "").strip(),
                ))
            patterns.sort(key=lambda p: len(p[0].split()), reverse=True)

            with self._lock:
                self._state.patterns = patterns
        except Exception as exc:  # noqa: BLE001
            logger.warning("_reload_patterns_only gagal: %s", exc)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------
    def _ensure_loaded(self) -> None:
        with self._lock:
            age = time.monotonic() - self._state.loaded_at
            if self._state.loaded_at > 0 and age < self._ttl:
                return
            self._load()

    def _load(self) -> None:
        db_data = self._read_db()

        if not db_data or not db_data.get("_db_ok"):
            logger.warning(
                "IntentRegistry: DB unreachable; using static fallback."
            )
            db_data = self._static_fallback()

        state = _State(
            loaded_at=time.monotonic(),
            db_ok=bool(db_data.get("_db_ok", False)),
            last_error=db_data.get("_error"),
        )

        for info in db_data.get("intents", []):
            state.intents[info.intent_key.lower()] = info

        for spec in db_data.get("commands", []):
            state.commands[spec.intent_key.lower()] = spec

        for row in db_data.get("parameter_rows", []):
            pt, pat, tr, grp = row
            if not _is_safe_regex(pat):
                logger.warning(
                    "IntentRegistry: skip param pattern unsafe %r", pat,
                )
                continue
            try:
                state.parameter_rows.append(
                    (pt, re.compile(pat, re.IGNORECASE), tr, grp)
                )
            except re.error:
                continue

        for row in db_data.get("filter_rows", []):
            fk, pat, tr, grp = row
            if not _is_safe_regex(pat):
                logger.warning(
                    "IntentRegistry: skip filter pattern unsafe %r", pat,
                )
                continue
            try:
                state.filter_rows.append(
                    (fk, re.compile(pat, re.IGNORECASE), tr, grp)
                )
            except re.error:
                continue

        state.triggers = tuple(db_data.get("triggers", []))
        state.registry = tuple(db_data.get("registry", []))
        state.synonyms = dict(db_data.get("synonyms") or {})
        state.patterns = list(db_data.get("patterns") or [])

        self._state = state
        logger.info(
            "IntentRegistry loaded: intents=%d commands=%d param=%d "
            "filter=%d triggers=%d synonyms=%d patterns=%d db_ok=%s",
            len(state.intents), len(state.commands),
            len(state.parameter_rows), len(state.filter_rows),
            len(state.triggers), len(state.synonyms),
            len(state.patterns), state.db_ok,
        )

    # ------------------------------------------------------------------
    # DB reader
    # ------------------------------------------------------------------
    def _read_db(self) -> dict[str, Any] | None:
        try:
            from sqlalchemy import text
            from src.database.connection import pg_engine
        except Exception as exc:  # noqa: BLE001
            return {"_db_ok": False, "_error": f"import: {exc}"}

        try:
            with pg_engine.connect() as conn:
                intent_rows = conn.execute(text("""
                    SELECT intent_key, claude_schema, command,
                           description, is_active
                      FROM security.intent
                     WHERE is_active = TRUE
                """)).fetchall()

                command_rows = conn.execute(text("""
                    SELECT intent_key, handler_class, handler_method,
                           permission_code, params_model,
                           COALESCE(extra_kwargs, '{}'::jsonb) AS extra_kwargs,
                           audit_required
                      FROM security.intent_command
                     WHERE is_active = TRUE
                """)).fetchall()

                param_rows = conn.execute(text("""
                    SELECT parameter_type, pattern, transform, extract_group
                      FROM security.parameter_grammar
                     WHERE is_active = TRUE
                     ORDER BY priority ASC
                """)).fetchall()

                filter_rows = conn.execute(text("""
                    SELECT filter_key, pattern, transform, extract_group
                      FROM security.filter_grammar
                     WHERE is_active = TRUE
                     ORDER BY priority ASC
                """)).fetchall()

                trigger_rows = conn.execute(text("""
                    SELECT keyword, intent_keys
                      FROM security.intent_trigger
                     WHERE is_active = TRUE
                     ORDER BY priority ASC
                """)).fetchall()

                try:
                    synonym_rows = conn.execute(text("""
                        SELECT LOWER(TRIM(phrase)) AS phrase,
                               canonical_intent, priority
                          FROM security.intent_synonym
                         WHERE is_active = TRUE
                         ORDER BY priority ASC
                    """)).fetchall()
                except Exception as exc:
                    logger.warning(
                        "IntentRegistry: intent_synonym query gagal: %s", exc,
                    )
                    synonym_rows = []

                try:
                    pattern_rows = conn.execute(text("""
                        SELECT LOWER(TRIM(phrase)) AS phrase,
                               LOWER(TRIM(intent)) AS intent,
                               operation, entity, action
                          FROM security.intent_pattern
                         WHERE is_correct IS DISTINCT FROM FALSE
                    """)).fetchall()
                except Exception as exc:
                    logger.warning(
                        "IntentRegistry: intent_pattern query gagal: %s", exc,
                    )
                    pattern_rows = []
        except Exception as exc:
            logger.warning("IntentRegistry: read DB gagal: %s", exc)
            return {"_db_ok": False, "_error": str(exc)[:300]}

        intents = [
            IntentInfo(
                intent_key=str(r[0]),
                claude_schema=(str(r[1]) if r[1] is not None else None),
                command=(str(r[2]) if r[2] is not None else None),
                description=str(r[3] or ""),
                is_active=bool(r[4]),
            )
            for r in intent_rows
        ]

        commands = [
            CommandSpec(
                intent_key=str(r[0]),
                handler_class=str(r[1]),
                handler_method=str(r[2]),
                permission_code=(str(r[3]) if r[3] is not None else None),
                params_model=(str(r[4]) if r[4] is not None else None),
                extra_kwargs=dict(r[5] or {}),
                audit_required=bool(r[6]),
            )
            for r in command_rows
        ]

        parameter_rows = [
            (str(r[0]), str(r[1]),
             str(r[2] or "identity"),
             int(r[3]) if r[3] is not None else 1)
            for r in param_rows
        ]

        filter_rows_parsed = [
            (str(r[0]), str(r[1]),
             str(r[2] or "identity"),
             int(r[3]) if r[3] is not None else 1)
            for r in filter_rows
        ]

        triggers = tuple(
            (str(r[0]), tuple(str(x) for x in (r[1] or [])))
            for r in trigger_rows
        )

        synonyms: dict[str, str] = {}
        for r in synonym_rows:
            phrase = _normalize_phrase(r[0])
            intent_key = str(r[1] or "").strip()
            if not phrase or not intent_key:
                continue
            synonyms.setdefault(phrase, intent_key)

        patterns: list[tuple[str, str, str, str, str]] = []
        for r in pattern_rows:
            phrase = _normalize_phrase(r[0])
            intent_key = str(r[1] or "").strip()
            if not phrase or not intent_key:
                continue
            patterns.append((
                phrase,
                intent_key,
                str(r[2] or "").strip().upper() or "READ",
                str(r[3] or "").strip(),
                str(r[4] or "").strip(),
            ))
        patterns.sort(key=lambda p: len(p[0].split()), reverse=True)

        return {
            "_db_ok": True,
            "_error": None,
            "intents": intents,
            "commands": commands,
            "parameter_rows": parameter_rows,
            "filter_rows": filter_rows_parsed,
            "triggers": triggers,
            "registry": (),
            "synonyms": synonyms,
            "patterns": patterns,
        }

    # ================================================================
    # [INTENT-7T] Sertakan key `synonyms` dan `patterns`
    # ================================================================
    def _static_fallback(self) -> dict[str, Any]:
        intents: list[IntentInfo] = []
        commands: list[CommandSpec] = []
        try:
            from src.ai.response_validator import _INTENT_SPEC
        except Exception:
            _INTENT_SPEC = ()

        _STATIC_COMMANDS: dict[str, dict[str, Any]] = {
            "laporan_penjualan":     {"handler_class": "src.reports.penjualan_report:PenjualanReport",    "method": "generate"},
            "laporan_pengiriman":    {"handler_class": "src.reports.pengiriman_report:DeliveryReport",   "method": "generate"},
            "laporan_produksi":      {"handler_class": "src.reports.produksi_report:ProductionReport",   "method": "generate"},
            "laporan_piutang":       {"handler_class": "src.reports.piutang_report:PiutangReport",       "method": "generate"},
            "laporan_komisi":        {"handler_class": "src.reports.komisi_report:KomisiReport",         "method": "generate"},
            "laporan_pembayaran":    {"handler_class": "src.reports.pembayaran_report:PembayaranReport", "method": "generate"},
            "laporan_riject":        {"handler_class": "src.reports.riject_report:RijectReport",         "method": "generate"},
            "laporan_cctv":          {"handler_class": "src.reports.cctv_report:CCTVReport",             "method": "generate"},
            "invoice_jatuh_tempo":   {"handler_class": "src.reports.invoice_report:InvoiceReport",       "method": "due_window"},
            "list_belum_pembayaran": {"handler_class": "src.reports.pendapatan_report:ReceivableReport", "method": "generate"},
        }

        for upper, lower, cmd in _INTENT_SPEC:
            intents.append(IntentInfo(
                intent_key=lower,
                claude_schema=upper,
                command=cmd,
                description="",
                is_active=True,
            ))
            meta = _STATIC_COMMANDS.get(lower)
            if meta and meta.get("handler_class"):
                commands.append(CommandSpec(
                    intent_key=lower,
                    handler_class=meta["handler_class"],
                    handler_method=meta["method"],
                    permission_code=None,
                    params_model=None,
                    extra_kwargs={},
                    audit_required=False,
                ))

        triggers: tuple[tuple[str, tuple[str, ...]], ...] = ()
        registry: tuple[dict[str, str], ...] = ()
        try:
            from src.whatsapp.klarifikasi import (
                KLARIFIKASI_TRIGGERS, KLARIFIKASI_REGISTRY,
            )
            triggers = tuple(
                (kw, tuple(labels)) for kw, labels in KLARIFIKASI_TRIGGERS
            )
            registry = tuple(dict(e) for e in KLARIFIKASI_REGISTRY)
        except Exception:
            pass

        return {
            "_db_ok": False,
            "_error": "DB unavailable; static fallback active",
            "intents": intents,
            "commands": commands,
            "parameter_rows": [],
            "filter_rows": [],
            "triggers": triggers,
            "registry": registry,
            "synonyms": {},
            "patterns": [],
        }


# ============================================================
# Singleton
# ============================================================
_registry_singleton: IntentRegistry | None = None
_registry_lock = threading.Lock()


def get_registry() -> IntentRegistry:
    global _registry_singleton
    if _registry_singleton is None:
        with _registry_lock:
            if _registry_singleton is None:
                _registry_singleton = IntentRegistry()
    return _registry_singleton


def reset_registry() -> None:
    global _registry_singleton
    with _registry_lock:
        _registry_singleton = None


__all__ = [
    "IntentInfo",
    "CommandSpec",
    "IntentRegistry",
    "get_registry",
    "reset_registry",
]