# /home/nitesane98/Documents/Sistadim-ERP/src/core/error_classification.py
from __future__ import annotations

from enum import Enum


class ErrorClass(Enum):
    """Klasifikasi error untuk keputusan retry/fallback."""

    TRANSIENT = "transient"
    PERMANENT = "permanent"
    UNKNOWN = "unknown"


# Kode error aplikasi yang bersifat PERMANEN (tidak layak retry/fallback)
PERMANENT_APP_CODES = frozenset({
    "RECORD_NOT_FOUND",
    "FORBIDDEN",
    "VALIDATION_ERROR",
    "CONFIRMATION_REQUIRED",
    "UNSUPPORTED_OPERATION",
    "INVALID_SOURCE",
    "MISSING_WORKSHEET",
    "WORKSHEET_NOT_FOUND",
    "CONTROL_SHEET_BLOCKED",
    "WRITE_CONTRACT_UNAVAILABLE",
    "TX_SOURCE_NOT_ALLOWED",
    "TX_EMPTY_ENTRIES",
    "TX_MISSING_WORKSHEET",
    "TX_JOURNAL_NOT_FOUND",
    "MISSING_ID_COLUMN",
    "ID_COLUMN_NOT_FOUND",
    "UNKNOWN_FIELD",
    "FORMULA_FIELD_BLOCKED",
    "EMPTY_HEADER",
    "INVALID_ROW_NUMBER",
    "DELETE_BLOCKED",
    "DELETE_DISABLED",
    "GATEWAY_UNAUTHORIZED",
    "MISSING_SPREADSHEET_PROPERTY",
    "SPREADSHEET_OPEN_FAILED",
    "NO_RESPONSE",
})


def classify_http_status(status: int) -> ErrorClass:
    """Klasifikasikan HTTP status code."""
    if 200 <= status < 300:
        return ErrorClass.UNKNOWN  # Success, not an error
    if 400 <= status < 500:
        return ErrorClass.PERMANENT
    if 500 <= status < 600:
        return ErrorClass.TRANSIENT
    return ErrorClass.UNKNOWN


def classify_transport_error(exc: Exception) -> ErrorClass:
    """Klasifikasikan error transport (timeout, connection error, dll)."""
    msg = str(exc).lower()
    transient_keywords = (
        "timeout",
        "timed out",
        "connection",
        "connect",
        "refused",
        "reset",
        "unreachable",
        "dns",
        "temporary",
        "try again",
        "rate limit",
        "quota",
        "busy",
        "service unavailable",
    )
    if any(kw in msg for kw in transient_keywords):
        return ErrorClass.TRANSIENT
    return ErrorClass.UNKNOWN


def classify_gateway_error(error: Exception | str, http_status: int | None = None, app_code: str | None = None) -> ErrorClass:
    """Klasifikasi error gateway terpusat (single source of truth).

    Prioritas:
    1. Kode aplikasi (app_code) dari response JSON
    2. HTTP status code
    3. Error message transport
    """
    # 1. Cek kode aplikasi dari GAS
    if app_code:
        code = str(app_code).strip().upper()
        if code in PERMANENT_APP_CODES:
            return ErrorClass.PERMANENT

    # 2. Cek HTTP status
    if http_status is not None:
        return classify_http_status(http_status)

    # 3. Cek error message transport
    if isinstance(error, Exception):
        return classify_transport_error(error)
    if isinstance(error, str):
        return classify_transport_error(Exception(error))

    return ErrorClass.UNKNOWN


def is_transient(error: Exception | str, http_status: int | None = None, app_code: str | None = None) -> bool:
    """Cek apakah error bersifat transient (layak retry/fallback)."""
    return classify_gateway_error(error, http_status, app_code) == ErrorClass.TRANSIENT


def is_permanent(error: Exception | str, http_status: int | None = None, app_code: str | None = None) -> bool:
    """Cek apakah error bersifat permanent (TIDAK layak retry/fallback)."""
    return classify_gateway_error(error, http_status, app_code) == ErrorClass.PERMANENT


__all__ = [
    "ErrorClass",
    "PERMANENT_APP_CODES",
    "classify_http_status",
    "classify_transport_error",
    "classify_gateway_error",
    "is_transient",
    "is_permanent",
]