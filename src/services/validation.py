# /home/nitesane98/Documents/Sistadim-ERP/src/services/validation.py
from __future__ import annotations

import math
import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

from src.core.constants import STATUSES
from src.core.exceptions import ValidationError, BusinessRuleError

# ============================================================
# PARSING / COERCION UTILITY (dipakai seluruh service & transform)
# ============================================================

_FORMULA_ERROR_RE = re.compile(
    r"^#(?:VALUE|N/A|REF|DIV/0|NAME|NULL|NUM|ERROR)[!?]?$",
    re.IGNORECASE,
)
_CURRENCY_RE = re.compile(r"rp\.?|idr", re.IGNORECASE)
_PLAIN_NUMERIC_RE = re.compile(r"\d+(?:[.,]\d+)*")

_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d/%m/%y",
    "%d-%m-%Y",
    "%d-%m-%y",
)


def is_formula_error(value: Any) -> bool:
    return bool(_FORMULA_ERROR_RE.match(str(value or "").strip()))


def to_num(v: Any) -> float:
    """Parse nilai numerik (ID/EN/mata uang/negatif).

    Raise ValueError bila malformed atau formula error.
    """
    if v is None:
        return 0.0
    if isinstance(v, bool):
        raise ValueError(f"Boolean is not a valid numeric value: {v!r}")
    if isinstance(v, (int, float, Decimal)):
        number = float(v)
        if not math.isfinite(number):
            raise ValueError(f"Non-finite numeric value: {v!r}")
        return number

    s = re.sub(r"\s+", "", str(v).replace("\u00a0", ""))

    if is_formula_error(s):
        raise ValueError(f"Formula error: {v!r}")

    parenthesized = s.startswith("(") and s.endswith(")")
    if parenthesized:
        s = s[1:-1]

    s = _CURRENCY_RE.sub("", s)

    negative = parenthesized
    if s.startswith("-"):
        negative = True
        s = s[1:]
    elif s.startswith("+"):
        s = s[1:]

    if not s or s in {"-", "\u2013", "\u2014"}:
        return 0.0
    if not _PLAIN_NUMERIC_RE.fullmatch(s):
        raise ValueError(f"Invalid numeric value: {v!r}")

    comma_count = s.count(",")
    dot_count = s.count(".")

    if comma_count and dot_count:
        if s.rfind(",") > s.rfind("."):
            normalized = s.replace(".", "").replace(",", ".")
        else:
            normalized = s.replace(",", "")
    elif dot_count > 1:
        parts = s.split(".")
        if all(len(part) == 3 for part in parts[1:]):
            normalized = "".join(parts)
        else:
            raise ValueError(f"Invalid numeric value: {v!r}")
    elif dot_count == 1:
        whole, fraction = s.split(".")
        normalized = (
            whole + fraction
            if len(fraction) == 3 and whole not in {"", "0"}
            else s
        )
    elif comma_count == 1:
        whole, fraction = s.split(",")
        if len(fraction) == 3 and whole not in {"", "0"}:
            normalized = whole + fraction
        else:
            normalized = whole + "." + fraction
    elif comma_count:
        parts = s.split(",")
        if all(len(part) == 3 for part in parts[1:]):
            normalized = "".join(parts)
        else:
            normalized = "".join(parts[:-1]) + "." + parts[-1]
    else:
        normalized = s

    try:
        number = float(Decimal(normalized))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid numeric value: {v!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"Non-finite numeric value: {v!r}")
    return -number if negative else number


def has_numeric_value(value: Any) -> bool:
    return value is not None and str(value).strip() not in {
        "", "-", "\u2013", "\u2014",
    }


def parse_date(v: Any) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime.combine(v, time.min)
    s = str(v).strip()
    if s == "":
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except Exception:
            pass
    return None


def format_date(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, date):
        return datetime.combine(v, time.min).strftime("%Y-%m-%d %H:%M:%S")
    s = str(v).strip()
    if s == "":
        return ""
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    return s


def is_date(v: Any) -> bool:
    return parse_date(v) is not None


# ============================================================
# BUSINESS VALIDATION UTILITY (existing)
# ============================================================

def require_fields(data: dict[str, Any], fields: set[str], label: str) -> None:
    missing = sorted(f for f in fields if data.get(f) in (None, ""))
    if missing:
        raise ValidationError(f"{label}: field wajib: {', '.join(missing)}")


def non_negative(value: Any, field: str) -> None:
    try:
        n = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field} harus berupa angka.") from exc
    if n < 0:
        raise ValidationError(f"{field} tidak boleh negatif.")


def validate_status(domain: str, status: str) -> None:
    allowed = STATUSES.get(domain)
    if allowed and status not in allowed:
        raise ValidationError(
            f"Status {domain} tidak valid: {status}. "
            f"Pilihan: {', '.join(sorted(allowed))}"
        )


def validate_quantity(value: Any, field: str = "quantity") -> None:
    non_negative(value, field)


def calculate_overdue(due_date: str, outstanding: float,
                      today: date | None = None) -> int:
    if outstanding <= 0:
        return 0
    try:
        due = date.fromisoformat(due_date)
    except ValueError as exc:
        raise ValidationError("tanggal_jatuh_tempo harus YYYY-MM-DD.") from exc
    current = today or date.today()
    return max(0, (current - due).days)


__all__ = [
    "is_formula_error",
    "to_num", "has_numeric_value",
    "parse_date", "format_date", "is_date",
    "require_fields", "non_negative", "validate_status",
    "validate_quantity", "calculate_overdue",
]