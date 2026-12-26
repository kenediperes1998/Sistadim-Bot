# /home/nitesane98/Documents/Sistadim-ERP/src/ai/response_validator.py
"""Boundary layer untuk seluruh output LLM.
Modul ini adalah SATU-SATUNYA pintu masuk yang menerima keluaran mentah
LLM ke dalam sistem ERP.
Data-driven: seluruh whitelist bersumber dari `_INTENT_SPEC` dan
konstanta slot/filter di bawah. Tidak ada string yang dikarang di
tempat lain.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable


# ============================================================
# SECTION 1 — KONTRAK INTENT
# ============================================================
_INTENT_SPEC: tuple[tuple[str | None, str, str | None], ...] = (
    # ---- Laporan (READ-ONLY) ----
    ("REPORT_SALES",         "laporan_penjualan",     "laporan penjualan"),
    ("REPORT_DELIVERY",      "laporan_pengiriman",    "laporan pengiriman"),
    ("REPORT_PRODUCTION",    "laporan_produksi",      "laporan produksi"),
    ("REPORT_RECEIVABLE",    "laporan_piutang",       "laporan piutang"),
    ("REPORT_REJECT",        "laporan_riject",        "laporan riject"),
    ("REPORT_CCTV",          "laporan_cctv",          "laporan cctv"),
    ("REPORT_COMMISSION",    "laporan_komisi",        "laporan komisi"),
    ("REPORT_PAYMENT",       "laporan_pembayaran",    "laporan pembayaran"),
    ("REPORT_AUDIT",         "laporan_audit",         "laporan audit"),
    ("INVOICE_DUE",          "invoice_jatuh_tempo",   "invoice jatuh tempo"),
    ("UNPAID_LIST",          "list_belum_pembayaran", "list belum pembayaran"),
    # ---- [REKOMENDASI] Identity (READ-ONLY) ----
    ("WHOAMI",               "whoami",                "whoami"),
    # ---- Input wizard ----
    ("INPUT_PRODUCTION",     "input_produksi",        "input produksi"),
    ("INPUT_DELIVERY",       "input_pengiriman",      "input pengiriman"),
    ("INPUT_SALES",          "input_penjualan",       "input penjualan"),
    ("INPUT_CCTV",           "input_cctv",            "input cctv"),
    ("INPUT_REJECT",         "input_riject",          "input riject"),
    ("INPUT_INVOICE",        "input_invoice",         "input invoice"),
    ("INPUT_PAYMENT",        "input_pembayaran",      "input pembayaran"),
    ("INPUT_COMMISSION",     "input_komisi",          "input komisi"),
    # ---- CRUD generik ----
    ("CRUD_READ",            "read",                  "read"),
    ("CRUD_CREATE",          "create",                "create"),
    ("CRUD_UPDATE",          "update",                "update"),
    ("CRUD_DELETE",          "delete",                "delete"),
    # ---- Menu ----
    ("KELOLA_DATA",          "kelola_data",           "kelola data"),
    ("HAPUS_DATA",           "hapus_data",            "hapus data"),
    ("REPORT_MENU",          "menu",                  "menu"),
    # ---- Informational ----
    ("HELP",                 "help",                  None),
    ("GREETING",             "greeting",              None),
    ("NONE",                 "unknown",               None),
    ("CUSTOM",               "custom",                None),
    (None,                   "clarification",         None),
)

CLAUDE_INTENT_SCHEMA: tuple[str, ...] = tuple(
    upper for upper, _, _ in _INTENT_SPEC if upper is not None
)

CLAUDE_INTENT_TO_CANONICAL: dict[str, str] = {
    upper: lower for upper, lower, _ in _INTENT_SPEC if upper is not None
}

ALLOWED_INTENTS: dict[str, str | None] = {
    lower: command for _, lower, command in _INTENT_SPEC
}

ALLOWED_INTENT_KEYS: frozenset[str] = frozenset(ALLOWED_INTENTS.keys())


# ============================================================
# SECTION 2 — KONTRAK SLOT (entity / preset / shift)
# ============================================================
ALLOWED_ENTITIES: tuple[str | None, ...] = (
    None,
    "penjualan", "produksi", "pengiriman", "invoice", "piutang",
    "pembayaran", "komisi", "cctv", "riject",
    "customer", "product", "category", "unit",
    "user", "role", "permission", "user_role", "user_scope",
    "request", "output", "audit_log",
)

ALLOWED_PRESETS: tuple[str | None, ...] = (
    None, "today", "yesterday", "this_week", "last_week",
    "this_month", "last_month", "this_year", "last_year",
)

ALLOWED_SHIFTS: tuple[str | None, ...] = (None, "S1", "S2", "S3")

_ALLOWED_PARAMETER_TYPES: frozenset[Any] = frozenset({
    None,
    "today", "yesterday",
    "date", "name", "month", "year",
    "latest", "range", "last_days",
    "today_shift", "yesterday_shift",
    "today_product", "yesterday_product",
    "due_day", "due_today", "due_date", "due_soon",
    "this_week", "last_week", "this_month", "last_month",
    "this_year", "last_year",
})


# ============================================================
# SECTION 3 — KONTRAK FILTER
# ============================================================
KNOWN_FILTER_KEYS: frozenset[str] = frozenset({
    # identitas / routing
    "nama_customer", "customer", "agen", "sub_agent", "sub_agen", "sheet",
    # produk
    "product_id", "produk", "nama_product", "product",
    # kendaraan
    "mobil", "nomor_mobil", "kendaraan",
    "supir", "driver", "supir_kenek",
    # operasional
    "shift", "mesin",
    # status
    "status", "status_transaksi", "status_piutang",
    "status_pembayaran", "status_komisi",
    "ambil_kirim",
    # dokumen
    "invoice_id", "no_inv", "record_id",
    # periode
    "date_preset", "start_date", "end_date",
    # flag boolean
    "hanya_belum_lunas", "unpaid",
    "hanya_tanpa_pembayaran", "no_payment",
    "has_payment",
    # rentang numerik
    "min_piutang", "max_piutang",
    "min_outstanding", "max_outstanding",
    "min_pembayaran", "max_pembayaran",
    "min_total_invoice", "max_total_invoice",
    "min_saldo", "max_saldo",
    "min_sisa_piutang", "max_sisa_piutang",
    "page", "page_size", "sort_by", "sort_dir",
    "q",
})

_NUMERIC_FILTER_KEYS: frozenset[str] = frozenset({
    "min_piutang", "max_piutang",
    "min_outstanding", "max_outstanding",
    "min_pembayaran", "max_pembayaran",
    "min_total_invoice", "max_total_invoice",
    "min_saldo", "max_saldo",
    "min_sisa_piutang", "max_sisa_piutang",
    "page", "page_size",
})

_BOOLEAN_FILTER_KEYS: frozenset[str] = frozenset({
    "hanya_belum_lunas", "unpaid",
    "hanya_tanpa_pembayaran", "no_payment",
    "has_payment",
})

_TRUE_TOKENS: frozenset[str] = frozenset({"1", "true", "yes", "ya", "y", "t"})
_FALSE_TOKENS: frozenset[str] = frozenset({"0", "false", "no", "tidak", "n", "f"})


# ============================================================
# SECTION 4 — KOSAKATA REJECTION (observability)
# ============================================================
class RejectionReason:
    NONE = "none"                             
    NOT_A_DICT = "not_a_dict"                 
    UNKNOWN_INTENT = "unknown_intent"         
    UNKNOWN_NONE_INTENT = "none_intent"     
    LOW_CONFIDENCE = "low_confidence"       
    INVALID_DATE = "invalid_date"     

_CONTROL_CHAR_REPLACE = "".join(
    chr(c) for c in range(0x00, 0x20) if c not in (0x09, 0x0A)
)
_ISO_DATE_DD_MM_YYYY = re.compile(r"^\d{2}-\d{2}-\d{4}$")
_MULTI_WS = re.compile(r"\s+")


def _normalize_intent(raw: Any) -> str:
    text = str(raw or "unknown").strip()
    if not text:
        return "unknown"

    lowered = text.lower()
    if lowered in ALLOWED_INTENT_KEYS:
        return lowered

    upper = text.upper()
    if upper in CLAUDE_INTENT_TO_CANONICAL:
        return CLAUDE_INTENT_TO_CANONICAL[upper]

    candidate = text.replace("-", "_").lower()
    if candidate in ALLOWED_INTENT_KEYS:
        return candidate

    raise AIResponseValidationError(f"Intent AI tidak diizinkan: {raw!r}")


def validate_confidence(
    value: Any,
    *,
    floor: float = 0.0,
    ceil: float = 1.0,
) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return float(floor)
    if n != n:  # NaN
        return float(floor)
    if n < floor:
        return float(floor)
    if n > ceil:
        return float(ceil)
    return n


def validate_safe_text(value: Any, *, max_len: int) -> str | None:
    if value is None:
        return None
    text = str(value)
    if _CONTROL_CHAR_REPLACE:
        text = text.translate({ord(c): " " for c in _CONTROL_CHAR_REPLACE})
    text = _MULTI_WS.sub(" ", text).strip()
    if not text:
        return None
    if max_len > 0 and len(text) > max_len:
        text = text[:max_len]
    return text


def validate_iso_date(value: Any) -> str | None:
    text = validate_safe_text(value, max_len=32)
    if text is None:
        return None
    if not _ISO_DATE_DD_MM_YYYY.match(text):
        return None
    try:
        datetime.strptime(text, "%d-%m-%Y")
    except ValueError:
        return None
    return text


def _match_enum(
    value: Any,
    *,
    allowed: tuple[str | None, ...],
    max_len: int,
    transform: Callable[[str], str],
) -> str | None:
    text = validate_safe_text(value, max_len=max_len)
    if text is None:
        return None
    transformed = transform(text)
    for candidate in allowed:
        if candidate is None:
            continue
        if candidate == transformed:
            return candidate
    lowered = transformed.casefold()
    for candidate in allowed:
        if candidate is None:
            continue
        if candidate.casefold() == lowered:
            return candidate
    return None


def validate_entity(value: Any) -> str | None:
    """Validasi field `entity` Claude terhadap `ALLOWED_ENTITIES`."""
    return _match_enum(
        value, allowed=ALLOWED_ENTITIES, max_len=60, transform=str.lower,
    )


def validate_preset(value: Any) -> str | None:
    """Validasi field `date_preset` Claude terhadap `ALLOWED_PRESETS`."""
    return _match_enum(
        value, allowed=ALLOWED_PRESETS, max_len=32, transform=str.lower,
    )


def validate_shift(value: Any) -> str | None:
    """Validasi field `shift` Claude terhadap `ALLOWED_SHIFTS`."""
    return _match_enum(
        value, allowed=ALLOWED_SHIFTS, max_len=8, transform=str.upper,
    )


def validate_sheet_against_catalog(
    value: Any,
    *,
    known_sheets: tuple[str, ...] | list[str] = (),
) -> str | None:
    text = validate_safe_text(value, max_len=160)
    if text is None:
        return None
    if not known_sheets:
        return text
    lowered = text.casefold()
    for s in known_sheets:
        if str(s).casefold() == lowered:
            return str(s)
    return None


def validate_product_against_catalog(
    value: Any,
    *,
    known_products: tuple[str, ...] | list[str] = (),
) -> str | None:
    """Pasangan `validate_sheet_against_catalog` untuk field `product`."""
    text = validate_safe_text(value, max_len=120)
    if text is None:
        return None
    if not known_products:
        return text
    lowered = text.casefold()
    for p in known_products:
        if str(p).casefold() == lowered:
            return str(p)
    return None


def _coerce_numeric(value: Any) -> float | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _coerce_boolean(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in _TRUE_TOKENS:
        return True
    if text in _FALSE_TOKENS:
        return False
    return None


def sanitize_filters(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    cleaned: dict[str, Any] = {}
    for raw_key, raw_value in value.items():
        key = str(raw_key or "").strip().lower()
        if not key:
            continue
        if key not in KNOWN_FILTER_KEYS:
            text = validate_safe_text(raw_value, max_len=200)
            if text:
                cleaned[key] = text
            continue
        if raw_value is None:
            continue

        if key in _NUMERIC_FILTER_KEYS:
            n = _coerce_numeric(raw_value)
            if n is None:
                continue
            cleaned[key] = n
            continue

        if key in _BOOLEAN_FILTER_KEYS:
            b = _coerce_boolean(raw_value)
            if b is None:
                continue
            cleaned[key] = b
            continue

        text = validate_safe_text(raw_value, max_len=200)
        if text is None:
            continue
        cleaned[key] = text

    return cleaned or None


# ============================================================
# SECTION 6 — COMPOSITE VALIDATOR
# ============================================================
def validate_claude_response_detailed(
    payload: Any,
    *,
    known_sheets: tuple[str, ...] | list[str] = (),
    known_products: tuple[str, ...] | list[str] = (),
    min_confidence: float = 0.0,
) -> tuple[dict[str, Any] | None, str]:
    if not isinstance(payload, dict):
        return None, RejectionReason.NOT_A_DICT

    raw_intent = payload.get("intent")
    try:
        intent_key = _normalize_intent(raw_intent if raw_intent is not None
                                       else "unknown")
    except AIResponseValidationError:
        return None, RejectionReason.UNKNOWN_INTENT

    if intent_key == "unknown":
        return None, RejectionReason.UNKNOWN_NONE_INTENT

    confidence = validate_confidence(payload.get("confidence"))

    raw_date = payload.get("date")
    if raw_date is None:
        date_value = None
    else:
        date_value = validate_iso_date(raw_date)
        if date_value is None:
            return None, RejectionReason.INVALID_DATE

    if confidence < min_confidence:
        return None, RejectionReason.LOW_CONFIDENCE

    result: dict[str, Any] = {
        "intent": intent_key,
        "entity": validate_entity(payload.get("entity")),
        "date": date_value,
        "date_preset": validate_preset(payload.get("date_preset")),
        "sheet": validate_sheet_against_catalog(
            payload.get("sheet"), known_sheets=known_sheets,
        ),
        "product": validate_product_against_catalog(
            payload.get("product"), known_products=known_products,
        ),
        "vehicle": validate_safe_text(payload.get("vehicle"), max_len=40),
        "shift": validate_shift(payload.get("shift")),
        "confidence": confidence,
        "reason": validate_safe_text(payload.get("reason"), max_len=240) or "",
    }
    return result, RejectionReason.NONE


def validate_claude_response(
    payload: Any,
    *,
    known_sheets: tuple[str, ...] | list[str] = (),
    known_products: tuple[str, ...] | list[str] = (),
    min_confidence: float = 0.0,
) -> dict[str, Any] | None:
    result, _ = validate_claude_response_detailed(
        payload,
        known_sheets=known_sheets,
        known_products=known_products,
        min_confidence=min_confidence,
    )
    return result


# ============================================================
# SECTION 7 — LEGACY GATE (backward compat)
# ============================================================
class AIResponseValidationError(ValueError):
    pass


def validate_ai_result(result: Any) -> dict[str, Any]:
    if not isinstance(result, dict):
        raise AIResponseValidationError("Output AI harus berupa object.")

    intent = _normalize_intent(result.get("intent") or "unknown")

    parameter = result.get("parameter")
    parameter_type = result.get("parameter_type")

    if parameter_type == "date":
        try:
            datetime.strptime(str(parameter), "%d-%m-%Y")
        except ValueError as exc:
            raise AIResponseValidationError(
                "Parameter tanggal AI harus DD-MM-YYYY."
            ) from exc

    if parameter_type not in _ALLOWED_PARAMETER_TYPES:
        raise AIResponseValidationError(
            f"parameter_type AI tidak diizinkan: {parameter_type!r}"
        )

    raw_conf = result.get("confidence")
    try:
        confidence = float(raw_conf) if raw_conf is not None else None
    except (TypeError, ValueError):
        confidence = None

    filters = sanitize_filters(result.get("filters"))

    return {
        "intent": intent,
        "parameter": str(parameter).strip() if parameter is not None else None,
        "parameter_type": (
            str(parameter_type).strip() if parameter_type is not None else None
        ),
        "confidence": confidence,
        "filters": filters,
    }


# ============================================================
# EKSPOR PUBLIK
# ============================================================
__all__ = [
    "CLAUDE_INTENT_SCHEMA",
    "CLAUDE_INTENT_TO_CANONICAL",
    "ALLOWED_INTENTS",
    "ALLOWED_INTENT_KEYS",
    "ALLOWED_ENTITIES",
    "ALLOWED_PRESETS",
    "ALLOWED_SHIFTS",
    "KNOWN_FILTER_KEYS",
    "RejectionReason",
    "validate_confidence",
    "validate_safe_text",
    "validate_iso_date",
    "validate_entity",
    "validate_preset",
    "validate_shift",
    "validate_sheet_against_catalog",
    "validate_product_against_catalog",
    "sanitize_filters",
    "validate_claude_response",
    "validate_claude_response_detailed",
    "AIResponseValidationError",
    "validate_ai_result",
]