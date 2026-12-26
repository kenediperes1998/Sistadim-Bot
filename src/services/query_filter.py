# /home/nitesane98/Documents/Sistadim-ERP/src/services/query_filter.py
"""QueryFilter — Advanced Search & Filter Builder + NLQ kanonik untuk seluruh report.

[CENTRAL-SEARCH] Sentralisasi seluruh kebutuhan filter/skema laporan.
Perbaikan audit T1–T11 terintegrasi (lihat komentar [FIX-Tn] pada titik
perubahan):

    T1  min_saldo / max_saldo         → diproses di `filter_rows`
    T2  min_sisa_piutang / max_...    → diproses di `filter_rows`
    T3  invoice_id / no_inv / record  → diproses di `filter_rows`
    T4  mesin                         → diproses di `filter_rows`
    T5  ambil_kirim                   → diproses di `filter_rows`
    T6  multi-value helper            → dipakai di `filter_rows`
    T7  status exact-match            → diganti fuzzy `search_values`
    T8  key skenario laporan hilang   → ditambah di whitelist
    T9  ColumnMap kurang field        → ditambah color/batch/sales/note/rate/
                                        reminder/mesin
    T10 regex NLQ status terbatas     → ditambah PERINGATAN/LANCAR/CASH/CPB
    T11 find_filters kurang key       → ditambah warna/batch/sales/note/
                                        reminder/rate/overdue

"""
from __future__ import annotations

import calendar
import hashlib
import json
import logging
import math
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable, Iterable, Sequence, Union


log = logging.getLogger(__name__)


# ============================================================
# Konstanta & Regex
# ============================================================
DAY_RANGE_RE = re.compile(r"^(\d{1,2})-(\d{1,2})(?:\|(\d{1,2})-(\d{4}))?$")

PERIOD_TODAY = "today"
PERIOD_YESTERDAY = "yesterday"
PERIOD_DATE = "date"
PERIOD_MONTH = "month"
PERIOD_YEAR = "year"
PERIOD_LAST_DAYS = "last_days"
PERIOD_RANGE = "range"
PERIOD_LATEST = "latest"
PERIOD_NAME = "name"
PERIOD_DUE_TODAY = "due_today"
PERIOD_DUE_DATE = "due_date"
PERIOD_DUE_DAY = "due_day"
PERIOD_DUE_SOON = "due_soon"

PERIOD_DAY = "day"

_PERIOD_TYPE_ALIASES: dict[str, str] = {}

ALL_PERIODS: frozenset[str] = frozenset({
    PERIOD_TODAY, PERIOD_YESTERDAY, PERIOD_DATE, PERIOD_MONTH,
    PERIOD_YEAR, PERIOD_LAST_DAYS, PERIOD_RANGE, PERIOD_LATEST,
    PERIOD_NAME, PERIOD_DUE_TODAY, PERIOD_DUE_DATE, PERIOD_DUE_DAY,
    PERIOD_DUE_SOON, PERIOD_DAY,
    *(_PERIOD_TYPE_ALIASES.keys()),
})

COMBINE_MERGE = "merge"
COMBINE_INTERSECT = "intersect"
COMBINE_ADVANCED_ONLY = "advanced_only"
COMBINE_NLQ_ONLY = "nlq_only"
COMBINE_EXPLICIT_ONLY = "explicit_only"
COMBINE_MODES: frozenset[str] = frozenset({
    COMBINE_MERGE, COMBINE_INTERSECT,
    COMBINE_ADVANCED_ONLY, COMBINE_NLQ_ONLY, COMBINE_EXPLICIT_ONLY,
})

COL_DATE = "tanggal"
COL_DUE = "jatuh_tempo_computed"
COL_SHEET = "_source_sheet"
COL_SUB_AGENT = "sub_agen"
COL_AGENT = "nama_agen"
COL_STATUS = "status_invoice"
COL_OUTSTANDING = "piutang_berjalan"
COL_TOTAL_INVOICE = "total_invoice"
COL_PAYMENT = "pembayaran"
COL_PIUTANG = "piutang_berjalan"
COL_SISA = "piutang_per_invoice"
COL_SALDO = "saldo_komisi"
COL_INVOICE_COUNT = "invoice_count"
COL_NO_INV = "no_inv"
COL_COLOR = "warna"
COL_BATCH = "batch_id"
COL_BATCH_SEQ = "batch_seq"
COL_BATCH_INDEX = "batch_index"
COL_SALES = "nama_sales"
COL_NOTE = "catatan"
COL_RATE = "rate"
COL_REMINDER = "reminder_terkirim"
COL_MESIN = "mesin"
COL_AMBIL_KIRIM = "ambil_kirim"
COL_HARI_LEWAT = "hari_lewat"
COL_PRODUK = "nama_produk"
COL_MOBIL = "mobil"
COL_SUPIR = "supir_kenek"
COL_SHIFT = "shift"

SQL_FIELD_TYPES: dict[str, str] = {
    "master_id": "number", "harga": "number", "jumlah": "number",
    "total_invoice": "number", "pembayaran": "number",
    "piutang_berjalan": "number", "komisi": "number", "debit": "number",
    "kredit": "number", "saldo": "number", "batch_seq": "number",
    "batch_index": "number", "running_total": "number", "termin_hari": "number",
    "agen_termin_hari": "number", "customer_id": "number",
    "termin_id": "number", "hari": "number",
    "agen_id": "number", "failed_login_count": "number",
    "pembayaran_num": "number", "debit_num": "number",
    "kredit_num": "number", "agen_pembayaran_total": "number",
    "komisi_nominal": "number", "komisi_cair": "number",
    "saldo_komisi": "number", "piutang_per_invoice": "number",
    "seq": "number", "total": "number", "stok_awal": "number",
    "m1": "number", "m2": "number", "m3": "number",
    "pengambilan_mobil": "number", "stok_akhir": "number",
    "qty_pengiriman": "number", "qty_cctv": "number", "selisih": "number",
    "rit": "number", "qty": "number",
    "rate": "number", "hari_lewat": "number",
    "tanggal": "date", "jatuh_tempo_computed": "date",
    "tanggal_mulai": "date", "tanggal_selesai": "date",
    "create_at": "date", "update_at": "date", "validated_at": "date",
    "tanggal_masuk": "date", "tanggal_keluar": "date", "timestamp": "date",
    "scope_required": "boolean", "full_access": "boolean",
    "reminder_terkirim": "boolean",
}

_FILTER_OPERATORS = {
    "eq": "eq", "=": "eq", "==": "eq",
    "neq": "neq", "!=": "neq", "<>": "neq",
    "gt": "gt", ">": "gt", "gte": "gte", ">=": "gte",
    "lt": "lt", "<": "lt", "lte": "lte", "<=": "lte",
    "contains": "contains", "not_contains": "not_contains",
    "starts_with": "starts_with", "ends_with": "ends_with",
    "in": "in", "not_in": "not_in",
    "between": "between", "not_between": "not_between",
    "is_null": "is_null", "isnull": "is_null",
    "is_not_null": "is_not_null", "not_null": "is_not_null",
    "is_empty": "is_empty", "is_not_empty": "is_not_empty",
}

_NULL_OPERATORS = {"is_null", "is_not_null", "is_empty", "is_not_empty"}
_ORDERED_OPERATORS = {"gt", "gte", "lt", "lte", "between", "not_between"}

_CLAUDE_FILTER_KEYS: frozenset[str] = frozenset({
    "nama_customer", "customer", "agen", "nama_agen", "sheet",
    "sub_agent", "sub_agen",
    "produk", "nama_produk", "nama_product",
    "mobil", "nomor_mobil", "kendaraan",
    "supir", "driver", "supir_kenek",
    "shift", "mesin", "ambil_kirim",
    "rit", "jam", "satuan",
    "status", "status_invoice", "status_transaksi",
    "status_piutang", "status_komisi",
    "invoice_id", "no_inv", "record_id",
    "hanya_belum_lunas", "unpaid",
    "hanya_tanpa_pembayaran", "no_payment", "has_payment",
    "has_note", "catatan", "with_note", "ada_catatan",
    "keterangan",
    "reminder_terkirim", "reminded", "has_reminder",
    "warna", "color", "warna_kertas",
    "batch", "batch_id", "batch_index", "batch_seq",
    "sales", "nama_sales", "sales_name",
    "rate", "min_rate", "max_rate",
    "min_komisi", "max_komisi",
    "hari_lewat", "overdue_days",
    "tanpa_jatuh_tempo", "has_due_date",
    "partially_paid",
    "min_outstanding", "max_outstanding",
    "min_piutang", "max_piutang",
    "min_total_invoice", "max_total_invoice",
    "min_pembayaran", "max_pembayaran",
    "min_saldo", "max_saldo",
    "min_sisa_piutang", "max_sisa_piutang",
    "page", "page_size", "sort_by", "sort_dir",
    "q",
})

_CLAUDE_NUMERIC_KEYS: frozenset[str] = frozenset({
    "min_outstanding", "max_outstanding",
    "min_piutang", "max_piutang",
    "min_total_invoice", "max_total_invoice",
    "min_pembayaran", "max_pembayaran",
    "min_saldo", "max_saldo",
    "min_sisa_piutang", "max_sisa_piutang",
    "min_rate", "max_rate", "rate", "hari_lewat",
    "min_komisi", "max_komisi",
    "batch_index", "batch_seq",
    "page", "page_size",
})

_CLAUDE_BOOLEAN_KEYS: frozenset[str] = frozenset({
    "hanya_belum_lunas", "unpaid",
    "hanya_tanpa_pembayaran", "no_payment", "has_payment",
    "has_note", "with_note", "ada_catatan",
    "reminder_terkirim", "reminded", "has_reminder",
    "tanpa_jatuh_tempo", "has_due_date",
    "partially_paid",
})

_CLAUDE_TRUE_TOKENS: frozenset[str] = frozenset({"1", "true", "yes", "ya", "y", "t"})
_CLAUDE_FALSE_TOKENS: frozenset[str] = frozenset({"0", "false", "no", "tidak", "n", "f"})

_CLAUDE_KEY_ALIASES: dict[str, str] = {
    "min_piutang": "min_outstanding",
    "max_piutang": "max_outstanding",
    "nama_agen": "nama_customer",
    "customer": "nama_customer",
    "sub_agen": "sub_agent",
    "nama_product": "produk",
    "nama_produk": "produk",
    "kendaraan": "mobil",
    "nomor_mobil": "mobil",
    "faktur": "invoice",
    "color": "warna",
    "warna_kertas": "warna",
    "batch": "batch_id",
    "sales_name": "sales",
    "nama_sales": "sales",
    "with_note": "has_note",
    "ada_catatan": "has_note",
    "reminded": "reminder_terkirim",
    "has_reminder": "reminder_terkirim",
    "min_komisi": "min_saldo",
    "max_komisi": "max_saldo",
    "overdue_days": "hari_lewat",
}


# ============================================================
# Primitive Parsing & Normalization
# ============================================================
def norm(value: Any) -> str:
    return " ".join(str("" if value is None else value).strip().lower().split())


def plate_norm(value: Any) -> str:
    return "".join(c for c in str(value or "").lower() if c.isalnum())


def to_number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            parsed = float(value)
        except OverflowError:
            return None
        return parsed if math.isfinite(parsed) else None
    raw = str(value).strip().lower()
    mult = 1.0
    for suffix, factor in (
        ("miliar", 1_000_000_000), ("milyar", 1_000_000_000),
        ("jt", 1_000_000), ("juta", 1_000_000),
        ("rb", 1_000), ("ribu", 1_000),
    ):
        if raw.endswith(suffix):
            mult = factor
            raw = raw[: -len(suffix)].strip()
            break
    for token in ("rp", "idr"):
        raw = raw.replace(token, "")
    raw = raw.strip()
    if not raw:
        return None
    if "," in raw and "." in raw:
        if raw.find(".") < raw.find(","):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        parts = raw.split(",")
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            raw = raw.replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "." in raw:
        parts = raw.split(".")
        if len(parts) > 1 and not all(len(p) == 3 for p in parts[1:]):
            pass
        else:
            raw = raw.replace(".", "")
    try:
        parsed = float(raw) * mult
        return parsed if math.isfinite(parsed) else None
    except (OverflowError, TypeError, ValueError):
        return None


def parse_date(value: Any, *, serial: bool = False) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})", raw)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    if serial:
        whole = re.split(r"[,.]", raw, maxsplit=1)[0].strip()
        if whole.isdigit():
            n = int(whole)
            if 20000 < n < 80000:
                return date(1899, 12, 30) + timedelta(days=n)
    return None


def parse_day_range(parameter: Any) -> tuple[int, int, str | None] | None:
    text = str(parameter or "").strip()
    if not text:
        return None
    m = DAY_RANGE_RE.match(text)
    if not m:
        return None
    start, end = int(m.group(1)), int(m.group(2))
    if not (1 <= start <= 31) or not (1 <= end <= 31) or end < start:
        return None
    month_spec = None
    if m.group(3) and m.group(4):
        mm = int(m.group(3))
        yyyy = int(m.group(4))
        if 1 <= mm <= 12:
            month_spec = f"{mm:02d}-{yyyy:04d}"
    return start, end, month_spec


def day_from_sheet_name(sheet: str) -> int | None:
    m = re.match(r"^\s*(\d{1,2})\s*[-\s]?S\d+\s*$", str(sheet or ""), re.I)
    if not m:
        return None
    day = int(m.group(1))
    return day if 1 <= day <= 31 else None


def month_year_from_month_spec(spec: str) -> tuple[int, int] | None:
    m = re.match(r"^(\d{1,2})-(\d{4})$", str(spec or "").strip())
    if not m:
        return None
    mm, yyyy = int(m.group(1)), int(m.group(2))
    if not (1 <= mm <= 12):
        return None
    return yyyy, mm


# ============================================================
# Advanced Search & Filter Builder Core Classes
# ============================================================
_INVALID = object()


@dataclass(frozen=True)
class FilterCriterion:
    field: str
    operator: str
    value: Any

    def evaluate(self, row: dict[str, Any]) -> bool:
        op = _FILTER_OPERATORS.get(str(self.operator).strip().lower())
        if op is None:
            raise ValueError(f"Operator filter tidak dikenal: {self.operator!r}")
        _validate_criterion_shape(self)
        row_val = row.get(self.field)
        is_null = row_val is None or row_val == ""
        if op == "is_null":
            return is_null
        if op == "is_not_null":
            return not is_null
        if op == "is_empty":
            return row_val == ""
        if op == "is_not_empty":
            return row_val is not None and row_val != ""
        if is_null:
            return False

        kind = _field_kind(self.field, row_val)
        actual = _coerce_filter_value(row_val, kind)
        if actual is _INVALID:
            return False
        if op in ("in", "not_in"):
            matches = any(actual == _coerce_filter_value(item, kind) for item in self.value)
            return matches if op == "in" else not matches
        if op in ("between", "not_between"):
            low = _coerce_filter_value(self.value[0], kind)
            high = _coerce_filter_value(self.value[1], kind)
            matches = (
                low is not _INVALID and high is not _INVALID
                and low <= actual <= high
            )
            return matches if op == "between" else not matches

        expected = _coerce_filter_value(self.value, kind)
        if expected is _INVALID:
            return False
        if op == "eq":
            return actual == expected
        if op == "neq":
            return actual != expected
        if op == "gt":
            return actual > expected
        if op == "gte":
            return actual >= expected
        if op == "lt":
            return actual < expected
        if op == "lte":
            return actual <= expected
        if op == "contains":
            return norm(self.value) in norm(row_val)
        if op == "not_contains":
            return norm(self.value) not in norm(row_val)
        if op == "starts_with":
            return norm(row_val).startswith(norm(self.value))
        if op == "ends_with":
            return norm(row_val).endswith(norm(self.value))
        return False


def _field_kind(field_name: str, value: Any) -> str:
    known = SQL_FIELD_TYPES.get(field_name)
    if known:
        return known
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, (date, datetime)):
        return "date"
    if isinstance(value, str):
        if parse_date(value):
            return "date"
        if to_number(value) is not None:
            return "number"
    return "text"


def _infer_field_kind(field_name: str, rows: Sequence[dict[str, Any]]) -> str | None:
    known = SQL_FIELD_TYPES.get(field_name)
    if known:
        return known
    kinds = {
        _field_kind(field_name, value)
        for row in rows
        if (value := row.get(field_name)) not in (None, "")
    }
    if len(kinds) > 1:
        raise ValueError(
            f"Tipe data kolom {field_name!r} tidak konsisten: "
            f"{', '.join(sorted(kinds))}"
        )
    return next(iter(kinds), None)


def _coerce_filter_value(value: Any, kind: str) -> Any:
    if value is None:
        return None
    if kind == "number":
        parsed = to_number(value)
        return _INVALID if parsed is None else parsed
    if kind == "date":
        parsed_date = parse_date(value)
        return _INVALID if parsed_date is None else parsed_date
    if kind == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"true", "1", "yes", "ya"}:
                return True
            if lowered in {"false", "0", "no", "tidak"}:
                return False
        return _INVALID
    if isinstance(value, (dict, list, tuple, set)):
        return _INVALID
    return norm(value)


@dataclass(frozen=True)
class FilterGroup:
    logic: str
    criteria: list[Union[FilterCriterion, "FilterGroup"]] = field(default_factory=list)

    def evaluate(self, row: dict[str, Any]) -> bool:
        logic = self.logic.upper()
        if logic not in {"AND", "OR"}:
            raise ValueError(f"Logika filter harus AND atau OR, bukan {self.logic!r}")
        evaluations = (criterion.evaluate(row) for criterion in self.criteria)
        return all(evaluations) if logic == "AND" else any(evaluations)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FilterGroup":
        return parse_filter_group(data)


def _validate_criterion_shape(criterion: FilterCriterion) -> None:
    op = _FILTER_OPERATORS.get(str(criterion.operator).strip().lower())
    if op is None:
        raise ValueError(f"Operator filter tidak dikenal: {criterion.operator!r}")
    if not isinstance(criterion.field, str) or not criterion.field.strip():
        raise ValueError("Field filter harus berupa nama kolom yang tidak kosong")
    if op in ("in", "not_in"):
        if not isinstance(criterion.value, (list, tuple, set)) or not criterion.value:
            raise ValueError(f"Operator {op} memerlukan daftar nilai yang tidak kosong")
    elif op in ("between", "not_between"):
        if not isinstance(criterion.value, (list, tuple)) or len(criterion.value) != 2:
            raise ValueError(f"Operator {op} memerlukan tepat dua nilai")
        if criterion.value[0] is None or criterion.value[1] is None:
            raise ValueError(f"Nilai {op} tidak boleh kosong")
    elif op not in _NULL_OPERATORS and criterion.value is None:
        raise ValueError(f"Operator {op} memerlukan nilai")
    if op in _ORDERED_OPERATORS and criterion.value is not None:
        values = criterion.value if op in ("between", "not_between") else (criterion.value,)
        if any(isinstance(value, (dict, list, tuple, set, bool)) for value in values):
            raise ValueError(f"Nilai operator {op} harus skalar numerik atau tanggal")
    if op in {"contains", "not_contains", "starts_with", "ends_with"}:
        if not isinstance(criterion.value, (str, int, float)):
            raise ValueError(f"Nilai operator {op} harus berupa teks atau angka")


def parse_filter_group(
    data: dict[str, Any] | None,
    *,
    _depth: int = 0,
    _node_count: list[int] | None = None,
) -> FilterGroup:
    if data is None:
        return FilterGroup(logic="AND", criteria=[])
    if not isinstance(data, dict):
        raise ValueError("Filter harus berupa object/dict")
    if _depth > 50:
        raise ValueError("Filter bersarang melebihi batas 50 tingkat")
    count = _node_count if _node_count is not None else [0]
    count[0] += 1
    if count[0] > 1000:
        raise ValueError("Filter melebihi batas 1000 kondisi")
    logic = str(data.get("logic", "AND")).strip().upper()
    if logic not in {"AND", "OR"}:
        raise ValueError(f"Logika filter harus AND atau OR, bukan {logic!r}")
    raw_criteria = data.get("criteria", [])
    if not isinstance(raw_criteria, (list, tuple)):
        raise ValueError("criteria harus berupa daftar")
    parsed: list[Union[FilterCriterion, FilterGroup]] = []
    for item in raw_criteria:
        count[0] += 1
        if count[0] > 1000:
            raise ValueError("Filter melebihi batas 1000 kondisi")
        if not isinstance(item, dict):
            raise ValueError("Setiap kriteria filter harus berupa object/dict")
        if "criteria" in item or "logic" in item:
            if "criteria" not in item:
                raise ValueError("Grup bersarang harus memiliki properti criteria")
            parsed.append(parse_filter_group(
                item, _depth=_depth + 1, _node_count=count
            ))
            continue
        if "field" not in item or "operator" not in item:
            raise ValueError("Kriteria harus memiliki field dan operator")
        criterion = FilterCriterion(
            field=item["field"],
            operator=str(item["operator"]),
            value=item.get("value"),
        )
        _validate_criterion_shape(criterion)
        parsed.append(criterion)
    return FilterGroup(logic=logic, criteria=parsed)


def validate_filter_group(
    group: FilterGroup,
    rows: Sequence[dict[str, Any]] = (),
) -> None:
    available_fields = {key for row in rows for key in row}

    def validate(node: Union[FilterGroup, FilterCriterion]) -> None:
        if isinstance(node, FilterGroup):
            for child in node.criteria:
                validate(child)
            return
        _validate_criterion_shape(node)
        if available_fields and node.field not in available_fields:
            raise ValueError(f"Kolom filter tidak tersedia pada data: {node.field!r}")
        kind = _infer_field_kind(node.field, rows)
        if kind is None:
            return
        op = _FILTER_OPERATORS[str(node.operator).strip().lower()]
        if kind == "text" and op in _ORDERED_OPERATORS:
            raise ValueError(f"Operator {op} tidak didukung untuk kolom teks {node.field!r}")
        if kind != "text" and op in {"contains", "not_contains", "starts_with", "ends_with"}:
            raise ValueError(f"Operator {op} hanya didukung untuk kolom teks")
        if op in _NULL_OPERATORS:
            return
        values = (
            node.value if op in ("in", "not_in", "between", "not_between")
            else (node.value,)
        )
        if any(_coerce_filter_value(value, kind) is _INVALID for value in values):
            raise ValueError(
                f"Nilai filter tidak sesuai tipe kolom {node.field!r} ({kind})"
            )
        if op in ("between", "not_between"):
            low, high = (_coerce_filter_value(value, kind) for value in values)
            if low > high:
                raise ValueError(f"Batas bawah {op} tidak boleh melebihi batas atas")

    validate(group)


# ============================================================
# Claude NLQ Resolver
# ============================================================
class ClaudeQueryResolver:
    _CACHE_TTL_SECONDS = 60
    _CACHE_MAX_ENTRIES = 512
    _CACHE_LOCK = threading.Lock()
    _CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

    def __init__(self, client: Any = None, *, timeout: float = 8.0):
        self._client = client
        self._timeout = float(timeout)

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from src.config.settings import settings
            if not str(getattr(settings, "claude_api_key", "") or "").strip():
                return None
            from src.ai.claude_client import ClaudeClient
            self._client = ClaudeClient(timeout=int(self._timeout) or None)
        except Exception as exc:  # noqa: BLE001
            log.info("ClaudeQueryResolver tidak tersedia: %s", exc)
            self._client = None
        return self._client

    @classmethod
    def _cache_get(cls, key: str) -> dict[str, Any] | None:
        now = time.monotonic()
        with cls._CACHE_LOCK:
            entry = cls._CACHE.get(key)
            if entry is None:
                return None
            stored_at, value = entry
            if (now - stored_at) >= cls._CACHE_TTL_SECONDS:
                cls._CACHE.pop(key, None)
                return None
            return dict(value)

    @classmethod
    def _cache_set(cls, key: str, value: dict[str, Any]) -> None:
        with cls._CACHE_LOCK:
            if len(cls._CACHE) >= cls._CACHE_MAX_ENTRIES:
                oldest = min(cls._CACHE.items(), key=lambda kv: kv[1][0])[0]
                cls._CACHE.pop(oldest, None)
            cls._CACHE[key] = (time.monotonic(), dict(value))

    @staticmethod
    def _build_prompt(query: str, context: dict[str, Any] | None) -> str:
        filter_keys = ", ".join(sorted(_CLAUDE_FILTER_KEYS))
        period_keys = ", ".join(sorted(ALL_PERIODS))
        context_text = json.dumps(
            context or {}, ensure_ascii=False, default=str,
        )[:600]
        return (
            "Anda adalah resolver NLQ untuk ChatBot-MPA. Tugas: mengubah "
            "kalimat bahasa Indonesia menjadi struktur JSON.\n"
            "JANGAN mengeksekusi apapun; JANGAN mengarang nilai di luar "
            "yang disebut user.\n\n"
            "Format keluaran JSON:\n"
            "{\n"
            '  "parameter": string|null,\n'
            '  "parameter_type": string|null,\n'
            '  "filters": { key: value },\n'
            '  "confidence": number (0..1)\n'
            "}\n\n"
            "parameter_type yang SAH (pilih salah satu atau null):\n"
            f"  {period_keys}\n\n"
            "Kaidah parameter_type:\n"
            "  - today / yesterday / date / month / year / range / last_days\n"
            "  - name  : bila yang diutamakan adalah nama (agen/customer/produk)\n"
            "  - latest: 'N data terakhir'\n"
            "  - due_today / due_date / due_day / due_soon : konteks jatuh tempo\n"
            "  - month : parameter harus 'MM-YYYY'\n"
            "  - year  : parameter harus 'YYYY'\n"
            "  - range : parameter harus 'DD-DD' atau 'DD-DD|MM-YYYY'\n"
            "  - date  : parameter harus 'DD-MM-YYYY'\n\n"
            "Key filters yang DIIZINKAN (case-sensitive):\n"
            f"  {filter_keys}\n\n"
            "Aturan filters:\n"
            "  - Angka threshold pakai format angka (mis. 1000000 untuk '1jt').\n"
            "  - Boolean pakai true/false.\n"
            "  - Jangan isi key 'parameter'/'parameter_type' di dalam filters.\n"
            "  - Jangan sertakan key di luar daftar — DIBUANG bila ada.\n\n"
            f"KONTEKS (opsional, non-otoritatif): {context_text}\n\n"
            f"PESAN USER:\n{query}\n\n"
            "Balas HANYA JSON object valid."
        )

    def _sanitize(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return {}
        result: dict[str, Any] = {
            "parameter": None,
            "parameter_type": None,
            "filters": {},
        }
        ptype_raw = payload.get("parameter_type")
        ptype = None
        if ptype_raw is not None:
            candidate = str(ptype_raw).strip().lower()
            if candidate in ALL_PERIODS:
                ptype = candidate
        result["parameter_type"] = ptype

        param_raw = payload.get("parameter")
        param = None
        if param_raw not in (None, ""):
            param = str(param_raw).strip()
        result["parameter"] = param
                
        filters_in = payload.get("filters")
        if isinstance(filters_in, dict):
            cleaned: dict[str, Any] = {}
            for raw_key, raw_value in filters_in.items():
                key = str(raw_key or "").strip()
                if not key:
                    continue
                original_key = key
                key = _CLAUDE_KEY_ALIASES.get(key, key)
                if (
                    original_key not in _CLAUDE_FILTER_KEYS
                    and key not in _CLAUDE_FILTER_KEYS
                ):
                    if raw_value is None:
                        continue
                    text = str(raw_value).strip()
                    if text:
                        cleaned[key] = text
                    continue
                if raw_value is None:
                    continue
        
                if key in _CLAUDE_NUMERIC_KEYS:
                    n = to_number(raw_value)
                    if n is None:
                        continue
                    cleaned[key] = n
                    continue
                if key in _CLAUDE_BOOLEAN_KEYS:
                    if isinstance(raw_value, bool):
                        cleaned[key] = raw_value
                        continue
                    token = str(raw_value).strip().lower()
                    if token in _CLAUDE_TRUE_TOKENS:
                        cleaned[key] = True
                    elif token in _CLAUDE_FALSE_TOKENS:
                        cleaned[key] = False
                    continue
                text = str(raw_value).strip()
                if not text:
                    continue
                cleaned[key] = text
            result["filters"] = cleaned
        return result

    def resolve(
        self,
        query: str,
        *,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        text = " ".join(str(query or "").split())
        if not text:
            return {}
        cache_key = hashlib.sha256(
            json.dumps(
                {"q": text, "c": context or {}},
                sort_keys=True, ensure_ascii=False, default=str,
            ).encode("utf-8")
        ).hexdigest()
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached
        client = self._get_client()
        if client is None:
            return {}
        try:
            raw = client.generate_json(self._build_prompt(text, context))
        except Exception as exc:  # noqa: BLE001
            log.warning("ClaudeQueryResolver gagal: %s", exc)
            return {}
        sanitized = self._sanitize(raw)
        if not sanitized or not (
            sanitized.get("parameter_type") or sanitized.get("filters")
        ):
            return {}
        self._cache_set(cache_key, sanitized)
        return sanitized


_default_claude_resolver: ClaudeQueryResolver | None = None
_default_claude_resolver_lock = threading.Lock()


def _get_default_claude_resolver() -> ClaudeQueryResolver:
    global _default_claude_resolver
    if _default_claude_resolver is None:
        with _default_claude_resolver_lock:
            if _default_claude_resolver is None:
                _default_claude_resolver = ClaudeQueryResolver()
    return _default_claude_resolver


def _claude_available() -> bool:
    try:
        from src.config.settings import settings
    except Exception:
        return False
    return bool(str(getattr(settings, "claude_api_key", "") or "").strip())


# ============================================================
# Advanced Filter Builder + NLQ + Explicit Filters
# ============================================================
def _split_advanced_from_explicit(
    filters: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    f = dict(filters or {})
    has_advanced = "advanced_filter" in f
    has_builder = "filter_builder" in f
    if has_advanced and has_builder:
        raise ValueError(
            "Gunakan hanya salah satu dari 'advanced_filter' atau "
            "'filter_builder'; keduanya diisi bersamaan."
        )
    advanced_raw = f.pop("advanced_filter", None)
    if advanced_raw is None:
        advanced_raw = f.pop("filter_builder", None)
    return f, advanced_raw


def combine_filters(
    *,
    nlq_filters: dict[str, Any] | None = None,
    explicit_filters: dict[str, Any] | None = None,
    mode: str = COMBINE_MERGE,
) -> dict[str, Any]:
    mode_norm = str(mode or COMBINE_MERGE).strip().lower()
    if mode_norm not in COMBINE_MODES:
        raise ValueError(
            f"combine_mode tidak dikenal: {mode!r}. "
            f"Pilih salah satu dari: {sorted(COMBINE_MODES)}"
        )
    nlq = dict(nlq_filters or {})
    explicit = dict(explicit_filters or {})
    if mode_norm == COMBINE_NLQ_ONLY:
        return dict(nlq)
    if mode_norm == COMBINE_EXPLICIT_ONLY:
        return dict(explicit)
    if mode_norm == COMBINE_INTERSECT:
        return {k: explicit[k] for k in explicit.keys() & nlq.keys()}
    merged: dict[str, Any] = dict(nlq)
    merged.update(explicit)
    return merged


def build_combined_group(
    *,
    nlq_filters: dict[str, Any] | None,
    advanced_filter: dict[str, Any] | None,
    mode: str = COMBINE_MERGE,
) -> FilterGroup | None:
    mode_norm = str(mode or COMBINE_MERGE).strip().lower()
    if mode_norm not in COMBINE_MODES:
        raise ValueError(
            f"combine_mode tidak dikenal: {mode!r}. "
            f"Pilih salah satu dari: {sorted(COMBINE_MODES)}"
        )
    criteria: list[Union[FilterCriterion, FilterGroup]] = []
    if advanced_filter is not None and mode_norm not in (
        COMBINE_NLQ_ONLY, COMBINE_EXPLICIT_ONLY,
    ):
        criteria.append(parse_filter_group(advanced_filter))
    if nlq_filters and mode_norm not in (
        COMBINE_ADVANCED_ONLY, COMBINE_EXPLICIT_ONLY,
    ):
        for key, value in nlq_filters.items():
            if value is None or value == "":
                continue
            if isinstance(value, bool):
                criteria.append(FilterCriterion(field=key, operator="eq", value=value))
            elif isinstance(value, (list, tuple, set)) and not isinstance(value, str):
                criteria.append(FilterCriterion(field=key, operator="in", value=list(value)))
            elif key in SQL_FIELD_TYPES:
                criteria.append(FilterCriterion(field=key, operator="contains", value=value))
    if not criteria:
        return None
    return FilterGroup(logic="AND", criteria=criteria)


# ============================================================
# Resolusi Periode
# ============================================================
@dataclass(frozen=True)
class Period:
    start: date | None
    end: date | None
    label: str
    kind: str
    day: int | None = None
    limit: int | None = None

    @property
    def is_bounded(self) -> bool:
        return self.start is not None and self.end is not None

    @property
    def is_due_aware(self) -> bool:
        return self.kind in {
            PERIOD_DUE_TODAY, PERIOD_DUE_DATE, PERIOD_DUE_DAY, PERIOD_DUE_SOON,
        }


def _preset_range(preset: str, today: date) -> tuple[date, date] | None:
    p = str(preset or "").strip().lower()
    if p == PERIOD_TODAY:
        return today, today
    if p == PERIOD_YESTERDAY:
        d = today - timedelta(days=1)
        return d, d
    if p == "this_week":
        return today - timedelta(days=today.weekday()), today
    if p == "last_week":
        start = today - timedelta(days=today.weekday() + 7)
        return start, start + timedelta(days=6)
    if p == "this_month":
        return today.replace(day=1), today
    if p == "last_month":
        last_prev = today.replace(day=1) - timedelta(days=1)
        return last_prev.replace(day=1), last_prev
    if p == "this_year":
        return today.replace(month=1, day=1), today
    if p == "last_year":
        y = today.year - 1
        return date(y, 1, 1), date(y, 12, 31)
    return None

def parse_date_range(parameter: Any) -> tuple[date, date] | None:
    text = str(parameter or "").strip()
    if not text:
        return None
    m = re.search(
        r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})\s*"
        r"(?:sampai(?:\s+dengan)?|s\.?d\.?|hingga|–|to|s/d)\s*"
        r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        text, re.I,
    )
    if not m:
        return None
    start = parse_date(m.group(1))
    end = parse_date(m.group(2))
    if start is None or end is None:
        return None
    if start > end:
        return None
    return start, end

def resolve_period(
    parameter: Any,
    parameter_type: Any,
    filters: dict[str, Any] | None = None,
    *,
    today: date | None = None,
    due_marker: bool = False,
    lookahead_days: int = 30,
) -> Period:
    base = today or date.today()
    filters = dict(filters or {})

    preset = filters.get("date_preset")
    if preset:
        rng = _preset_range(str(preset), base)
        if rng:
            s, e = rng
            return Period(s, e, _label_for_range(s, e, str(preset)), str(preset))

    if filters.get("start_date") and filters.get("end_date"):
        s = parse_date(filters["start_date"])
        e = parse_date(filters["end_date"])
        if s and e and s <= e:
            return Period(
                s, e,
                f"{s.strftime('%d-%m-%Y')} s.d. {e.strftime('%d-%m-%Y')}",
                PERIOD_RANGE,
            )

    ptype = str(parameter_type or "").strip().lower()
    param = parameter

    if due_marker:
        if ptype in ("", PERIOD_TODAY):
            return Period(base, base, "Hari Ini", PERIOD_DUE_TODAY)
        if ptype == PERIOD_YESTERDAY:
            d = base - timedelta(days=1)
            return Period(d, d, "Kemarin", PERIOD_DUE_DATE)
        if ptype == PERIOD_DATE:
            d = parse_date(param)
            if d:
                return Period(d, d, d.strftime("%d-%m-%Y"), PERIOD_DUE_DATE)
        if ptype == PERIOD_DUE_DAY:
            try:
                day = int(str(param).strip())
            except (TypeError, ValueError):
                return Period(None, None, "Due Day", PERIOD_DUE_DAY, day=None)
            if 1 <= day <= 31:
                return Period(None, None, f"Tanggal {day}", PERIOD_DUE_DAY, day=day)
    
    if ptype == PERIOD_TODAY:
        return Period(base, base, "Hari Ini", PERIOD_TODAY)
    if ptype == PERIOD_YESTERDAY:
        d = base - timedelta(days=1)
        return Period(d, d, "Kemarin", PERIOD_YESTERDAY)
    if ptype in {
        "this_week", "last_week",
        "this_month", "last_month",
        "this_year", "last_year",
    }:
        rng = _preset_range(ptype, base)
        if rng:
            s, e = rng
            return Period(s, e, _label_for_range(s, e, ptype), ptype)

    if ptype == PERIOD_LAST_DAYS:
        try:
            days = max(int(param), 1)
        except (TypeError, ValueError):
            days = 30
        start = base - timedelta(days=days - 1)
        return Period(start, base, f"{days} Hari Terakhir", PERIOD_LAST_DAYS)

    if ptype == PERIOD_RANGE:
        parsed = parse_day_range(param)
        if parsed:
            start_d, end_d, month_spec = parsed
            if month_spec:
                parsed_my = month_year_from_month_spec(month_spec)
                if not parsed_my:
                    return Period(None, None, "Range", PERIOD_RANGE)
                yyyy, mm = parsed_my
                last_day = calendar.monthrange(yyyy, mm)[1]
                end_d = min(end_d, last_day)
                return Period(
                    date(yyyy, mm, start_d), date(yyyy, mm, end_d),
                    f"Tanggal {start_d} s.d. {end_d} ({month_spec})",
                    PERIOD_RANGE,
                )
            last_day = calendar.monthrange(base.year, base.month)[1]
            end_d = min(end_d, last_day)
            return Period(
                date(base.year, base.month, start_d),
                date(base.year, base.month, end_d),
                f"Tanggal {start_d} s.d. {end_d}",
                PERIOD_RANGE,
            )

        _dr = parse_date_range(param)
        if _dr:
            s, e = _dr
            return Period(
                s, e,
                f"{s.strftime('%d-%m-%Y')} s.d. {e.strftime('%d-%m-%Y')}",
                PERIOD_RANGE,
            )
        return Period(None, None, "Range", PERIOD_RANGE)

    if ptype == PERIOD_DATE:
        d = parse_date(param)
        if d:
            return Period(d, d, d.strftime("%d-%m-%Y"), PERIOD_DATE)
        return Period(None, None, "Tanggal", PERIOD_DATE)

    if ptype == PERIOD_MONTH:
        spec = str(param or "").strip()
        parsed_my = month_year_from_month_spec(spec)
        if not parsed_my:
            return Period(None, None, f"Bulan {spec}", PERIOD_MONTH)
        yyyy, mm = parsed_my
        start = date(yyyy, mm, 1)
        last_day = calendar.monthrange(yyyy, mm)[1]
        return Period(start, date(yyyy, mm, last_day), f"Bulan {spec}", PERIOD_MONTH)

    if ptype == PERIOD_YEAR:
        try:
            y = int(str(param).strip())
        except (TypeError, ValueError):
            return Period(None, None, "Tahun", PERIOD_YEAR)
        return Period(date(y, 1, 1), date(y, 12, 31), f"Tahun {y}", PERIOD_YEAR)

    if ptype == PERIOD_LATEST:
        try:
            limit = max(int(param), 1)
        except (TypeError, ValueError):
            limit = 10
        return Period(None, None, f"{limit} data terakhir", PERIOD_LATEST, limit=limit)

    if ptype == PERIOD_DUE_SOON:
        try:
            n = max(int(param), 1)
        except (TypeError, ValueError):
            n = lookahead_days
        return Period(base, base + timedelta(days=n), f"{n} Hari Ke Depan", PERIOD_DUE_SOON)

    if ptype == PERIOD_NAME:
        return Period(None, None, str(param or ""), PERIOD_NAME)

    if ptype == PERIOD_DAY:
        try:
            day = int(str(param).strip())
        except (TypeError, ValueError):
            return Period(None, None, "Hari", PERIOD_DAY, day=None)
        if 1 <= day <= 31:
            return Period(None, None, f"Tanggal {day}", PERIOD_DAY, day=day)
        return Period(None, None, "Hari", PERIOD_DAY)

    return Period(None, None, "Semua", "")


def _label_for_range(s: date, e: date, kind: str) -> str:
    if kind == PERIOD_TODAY:
        return "Hari Ini"
    if kind == PERIOD_YESTERDAY:
        return "Kemarin"
    if s == e:
        return s.strftime("%d-%m-%Y")
    return f"{s.strftime('%d-%m-%Y')} s.d. {e.strftime('%d-%m-%Y')}"


# ============================================================
# Search & Selection Utilities
# ============================================================
def search_values(haystack: Any, query: Any) -> bool:
    q = norm(query)
    if not q:
        return True
    tokens = q.split()
    hay = norm(haystack)
    return all(t in hay for t in tokens)


def search_any(values: Iterable[Any], query: Any) -> bool:
    q = norm(query)
    if not q:
        return True
    tokens = q.split()
    hay = " | ".join(norm(v) for v in values if v not in (None, ""))
    return all(t in hay for t in tokens)


def search_sheets(
    sheets: Sequence[str],
    filters: dict[str, Any] | None,
    *,
    extra_keys: Sequence[str] = (
        "q", "nama_customer", "customer", "nama_agen", "agen", "sheet",
    ),
) -> list[str]:
    filters = dict(filters or {})
    for key in extra_keys:
        raw = filters.get(key)
        if raw:
            return [s for s in sheets if search_values(s, raw)]
    return list(sheets)


_MULTI_VALUE_SPLIT_RE = re.compile(
    r"\s*(?:,|;|\bdan\b|\bserta\b|\blalu\b|\+|\&)\s*",
    re.IGNORECASE,
)


def split_multi_value(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    parts = _MULTI_VALUE_SPLIT_RE.split(str(value))
    out: list[str] = []
    for part in parts:
        clean = " ".join(str(part or "").strip().split())
        if clean:
            out.append(clean)
    return out


def search_values_multi(haystack: Any, query: Any) -> bool:
    parts = split_multi_value(query)
    if not parts:
        return True
    return any(search_values(haystack, part) for part in parts)


def search_any_multi(values: Iterable[Any], query: Any) -> bool:
    parts = split_multi_value(query)
    if not parts:
        return True
    return any(search_any(values, part) for part in parts)


# ============================================================
# Parser helpers
# ============================================================
_NLQ_MONTHS: dict[str, int] = {
    "januari": 1, "jan": 1,
    "februari": 2, "feb": 2,
    "maret": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5,
    "juni": 6, "jun": 6,
    "juli": 7, "jul": 7,
    "agustus": 8, "agu": 8, "ags": 8,
    "september": 9, "sep": 9,
    "oktober": 10, "okt": 10,
    "november": 11, "nov": 11,
    "desember": 12, "des": 12,
}

_NAME_TERMINATORS: tuple[str, ...] = (
    "hari", "tanggal", "bulan", "tahun", "periode", "shift",
    "status", "yang", "dan", "dengan", "untuk", "pada", "di", "ke",
    "mobil", "kendaraan", "supir", "driver", "produk", "barang",
    "ambil", "kirim", "atas", "bawah", "minimal", "maksimal",
    "urutkan", "sort", "sortir", "halaman", "page",
    "warna", "batch", "sales", "catatan", "reminder", "rate", "mesin",
)

_CATCHALL_STOPWORDS: frozenset[str] = frozenset({
    "hari", "tanggal", "bulan", "tahun", "periode", "shift",
    "status", "yang", "yg", "dan", "atau", "dengan", "dg", "dgn",
    "untuk", "utk", "di", "ke", "dari", "dri", "pada", "sampai",
    "adalah", "itu", "ini", "saja", "sahaja",
    "mohon", "tolong", "silakan", "silahkan", "coba", "minta",
    "ingin", "mau", "pengen", "butuh", "kasih", "beri", "berikan",
    "bantu", "bantuin",
    "lihat", "lihatkan", "tampilkan", "tunjukkan", "show",
    "cek", "cari", "data", "informasi", "info", "daftar", "list",
    "semua", "seluruh", "keseluruhan",
    "lunas", "belum", "sudah", "jatuh", "tempo", "tenggang",
})

_HONORIFICS: frozenset[str] = frozenset({
    "pak", "bu", "mas", "mbak", "bang", "kak", "bos", "gan",
    "bro", "min", "admin", "bapak", "ibu", "saudara", "saudari",
})

_KNOWN_COLORS: frozenset[str] = frozenset({
    "hijau", "pink", "biru", "merah", "kuning", "orange", "ungu",
})

_KNOWN_STATUSES: frozenset[str] = frozenset({
    "lunas", "peringatan", "lancar", "cash", "cpb",
    "overdue", "pending", "tertunda",
})


def _name_terminators_alt() -> str:
    return "|".join(re.escape(t) for t in _NAME_TERMINATORS)


def _catchall_stopwords_alt() -> str:
    return "|".join(re.escape(t) for t in _CATCHALL_STOPWORDS)

_TRAILING_PERIOD_RE = re.compile(
    r"\s+(?:hari\s+ini|hari\s+kemarin|hari\s+kemaren|"
    r"kemarin|kemaren|today|yesterday|"
    r"minggu\s+ini|minggu\s+lalu|minggu\s+kemarin|"
    r"bulan\s+ini|bulan\s+lalu|bulan\s+kemarin|"
    r"tahun\s+ini|tahun\s+lalu|tahun\s+kemarin|"
    r"sekarang|saat\s+ini|"
    r"this\s+week|this\s+month|this\s+year|"
    r"last\s+week|last\s+month|last\s+year)\s*$",
    re.IGNORECASE,
)


def _strip_trailing_period(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    stripped = _TRAILING_PERIOD_RE.sub("", value).strip(" .")
    return stripped or value


def clean_name(value: Any) -> str | None:
    if value is None:
        return None
    tokens = " ".join(str(value).strip().split()).split()
    while tokens and tokens[0].lower() in _HONORIFICS:
        tokens.pop(0)
    if not tokens:
        return None
    return " ".join(tokens)

_ENTITY_PREFIX_RE = re.compile(
    r"^(?:agen|customer|pelanggan|agent)\s+", re.IGNORECASE,
)

def _strip_entity_prefix(value: str) -> str:
    """[FIX-ENTITY-PREFIX] Hapus prefix opsional `agen/customer/pelanggan/agent`.

    Prefix ini BUKAN bagian nama. Tanpa strip, `find_parameter` komisi
    menghasilkan `"agen pak ovral"` sehingga `filters["nama_agen"]`
    gagal search saat `find_filters` tidak menyediakan `nama_customer`.
    """
    return _ENTITY_PREFIX_RE.sub("", str(value or "").strip()).strip()

def is_all_stopwords(candidate: Any) -> bool:
    text = " ".join(str(candidate or "").lower().split())
    if not text:
        return True
    tokens = text.split()
    return all(tok in _CATCHALL_STOPWORDS for tok in tokens)


# ====================================================================
# [FITUR-INVOICE-CUSTOM-RANGE] Parser perintah invoice custom range
# ====================================================================
RE_INVOICE_CUSTOM_RANGE = re.compile(
    r"\b(?:buat(?:kan)?|bikin|generate|terbitkan)\s+"
    r"(?:saya\s+)?invoice\s+"
    r"(?:agen|customer|pelanggan)?\s*"
    r"([a-zA-Z][a-zA-Z0-9 .&'/-]+?)\s+"
    r"(?:dari\s+(?:tanggal\s+)?)?"
    r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})\s+"
    r"(?:sampai(?:\s+dengan)?|s/d|s\.d\.?|hingga|-|to)\s+"
    r"(?:tanggal\s+)?"
    r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b",
    re.IGNORECASE,
)


def parse_invoice_custom_range(text):
    """Return dict {"agen", "start", "end"} atau None.

    Return None bila bukan pola custom-range invoice.
    """
    m = RE_INVOICE_CUSTOM_RANGE.search(str(text or ""))
    if not m:
        return None
    agen = " ".join(m.group(1).strip().split())
    if not agen or is_all_stopwords(agen):
        return None
    return {
        "agen":  agen,
        "start": "{:02d}-{:02d}-{}".format(
            int(m.group(2)), int(m.group(3)), m.group(4)
        ),
        "end":   "{:02d}-{:02d}-{}".format(
            int(m.group(5)), int(m.group(6)), m.group(7)
        ),
    }
    
# ====================================================================
# [ONE-SHOT-PAYMENT] Parser perintah pembayaran satu-baris.
# ====================================================================
_PAYMENT_ONE_SHOT_RE = re.compile(
    r"^\s*"
    r"(?:pembayaran\s+masuk|catat\s+pembayaran|input\s+pembayaran|bayar)\b"
    r"\s+"
    r"(?:agen|customer|pelanggan)?\s*"
    r"(?P<agen>[a-z][a-z0-9 .&'/-]*?)"
    r"\s+"
    r"(?:customer\s+(?P<customer>[a-z][a-z0-9 .&'/-]*?)\s+)?"
    r"(?P<tanggal>\d{1,2}[-/]\d{1,2}[-/]\d{4})"
    r"\s+"
    r"(?:(?:sebesar|senilai|sejumlah)\s+)?"
    r"(?:rp\.?\s*)?"
    r"(?P<amount>[\d.,]+(?:\s*(?:juta|jt|ribu|rb))?)"
    r"\s*$",
    re.IGNORECASE,
)


def parse_payment_one_shot(text):
    if not text:
        return None
    m = _PAYMENT_ONE_SHOT_RE.match(str(text).strip())
    if m is None:
        return None

    agen_hint = (m.group("agen") or "").strip()
    customer_hint = (m.group("customer") or "").strip() or None
    tanggal_raw = (m.group("tanggal") or "").strip()
    amount_raw = (m.group("amount") or "").strip()

    if not agen_hint or not tanggal_raw or not amount_raw:
        return None

    tanggal_date = parse_date(tanggal_raw)
    if tanggal_date is None:
        return None

    amount = parse_user_number(amount_raw)
    if amount <= 0:
        return None

    return {
        "agen": agen_hint,
        "customer": customer_hint,
        "tanggal": tanggal_raw,
        "tanggal_date": tanggal_date,
        "amount": amount,
    }

# ============================================================
# [CENTRALIZED-REPORT-MODE]
# ============================================================
RE_PIUTANG_SUMMARY = re.compile(
    r"\b(?:ringkasan|total)\s+(?:piutang|penerimaan)\b"
    r"|\b(?:piutang|penerimaan)\s+(?:total|ringkasan|summary)\b",
    re.IGNORECASE,
)
RE_PIUTANG_COMPACT = re.compile(
    r"\bpiutang\s+(?:semua(?:\s+agen)?|compact|snapshot|list|daftar)\b"
    r"|\b(?:semua|list|daftar|compact|snapshot)\s+piutang\b",
    re.IGNORECASE,
)
RE_PIUTANG_NAME = re.compile(
    r"\bpiutang\s+"
    r"(?!semua\b|compact\b|snapshot\b|list\b|daftar\b|"
    r"total\b|ringkasan\b|summary\b)"
    r"([a-z][a-z0-9 .&'/-]+?)\s*$",
    re.IGNORECASE,
)
RE_PAYMENT_INVOICE = re.compile(
    r"\bpembayaran\s+invoice\b", re.IGNORECASE,
)
RE_PAYMENT_NAME = re.compile(
    r"\b(?:detail\s+|riwayat\s+)?pembayaran\s+"
    r"(?!semua\b|compact\b|snapshot\b|list\b|daftar\b|"
    r"terbesar\b|bulan\b|hari\b|total\b|ringkasan\b|invoice\b|"
    r"masuk\b|per\b|berdasarkan\b)"
    r"([a-z][a-z0-9 .&'/-]*?)\s*$",
    re.IGNORECASE,
)
_RE_PAYMENT_HONORIFIC_PREFIX = re.compile(
    r"^(?:agen|customer|pelanggan)\s+", re.IGNORECASE,
)

_RE_PAYMENT_TEMPORAL_SUFFIX = re.compile(
    r"\b(?:hari\s+ini|kemarin|kemaren|yesterday|today|bulan|tahun)\b",
    re.IGNORECASE,
)

_GENERIC_NAME_PHRASES: frozenset[str] = frozenset({
    "semua agen", "semua customer", "semua pelanggan",
    "semua agent", "semua sheet", "semua",
    "all agen", "all customer", "all pelanggan",
    "all agent", "all sheet", "all",
    "seluruh agen", "seluruh customer", "seluruh pelanggan",
    "seluruh agent", "seluruh",
    "keseluruhan agen", "keseluruhan customer",
    "keseluruhan",
})


def _is_generic_name_phrase(value: Any) -> bool:
    normalized = " ".join(str(value or "").lower().split())
    return normalized in _GENERIC_NAME_PHRASES

def is_piutang_summary(text: str) -> bool:
    return bool(RE_PIUTANG_SUMMARY.search(str(text or "")))


def is_piutang_compact(text: str) -> bool:
    return bool(RE_PIUTANG_COMPACT.search(str(text or "")))


def is_piutang_specific_mode(text: str) -> bool:
    text_norm = str(text or "")
    return bool(
        RE_PIUTANG_SUMMARY.search(text_norm)
        or RE_PIUTANG_COMPACT.search(text_norm)
    )


def extract_piutang_name(text: str) -> str | None:
    text_norm = " ".join(str(text or "").lower().split())
    if not text_norm:
        return None
    m = RE_PIUTANG_NAME.search(text_norm)
    if not m:
        return None
    candidate = clean_name(_strip_entity_prefix(m.group(1)))
    if candidate and not is_all_stopwords(candidate):
        return candidate
    return None


def is_payment_invoice(text: str) -> bool:
    return bool(RE_PAYMENT_INVOICE.search(str(text or "")))


def extract_payment_name(text: str) -> str | None:
    text_norm = " ".join(str(text or "").lower().split())
    if not text_norm:
        return None
    m = RE_PAYMENT_NAME.search(text_norm)
    if not m:
        return None
    raw = m.group(1).strip()
    raw = _RE_PAYMENT_HONORIFIC_PREFIX.sub("", raw)
    if _RE_PAYMENT_TEMPORAL_SUFFIX.search(raw):
        return None
    candidate = clean_name(raw)
    if candidate and not is_all_stopwords(candidate):
        return candidate
    return None


_PAYMENT_MODE_TYPES: frozenset[str] = frozenset({
    "today_total",
    "month_total",
    "top",
    "unpaid_agents",
    "per_agent",
    "summary",
    "compact",
    "rekap_tanggal",
    "invoice",
})

def is_payment_specific_mode(text: str) -> bool:
    _, ptype = find_parameter(text)
    return ptype in _PAYMENT_MODE_TYPES

def parse_user_number(value: Any) -> float:
    return float(to_number(value) or 0.0)


def find_parameter(value: str) -> tuple[str | None, str | None]:
    low = " ".join(str(value or "").lower().split())
    if not low:
        return None, None
    try:
        from src.services.intent_registry import get_registry as _get_reg
        _db_result = _get_reg().get_parameter(low)
        if _db_result is not None:
            return _db_result
    except Exception:
        pass

    today_d = date.today()
    
    _custom = parse_invoice_custom_range(low)
    if _custom:
        return _custom["agen"], "invoice_custom_range"

    # =================================================================
    # 1. KOMISI MODES
    # =================================================================
    if "komisi" in low:
        if re.search(r"\b(?:validasi|cek)\s+saldo\s+komisi\b", low):
            return None, "komisi_validate"

        if re.search(r"\b(?:kirim|reminder)\s+(?:rekap\s+)?komisi\b", low):
            return None, "komisi_send_recap"

        if re.search(r"\b(?:download|export|unduh)\s+(?:excel|csv)\s+komisi\b", low):
            return ("csv" if "csv" in low else "excel"), "komisi_export"

        if re.search(
            r"\b(?:bandingkan|perbandingan)\s+komisi\b"
            r"|\bkomisi\s+naik\s+atau\s+turun\b",
            low,
        ):
            return None, "komisi_compare"

        m = re.search(r"\bkomisi\s+rate\s+(?:rp\s*)?([\d.,]+)", low)
        if m:
            n = to_number(m.group(1))
            if n is not None:
                return str(int(n)), "komisi_by_rate"

        m = re.search(
            r"\b(?:detail|riwayat)\s+komisi\s+(?:agen\s+)?([a-z][a-z0-9 .&'/-]+?)\s*$",
            low,
        )
        if m:
            cand = clean_name(m.group(1))
            if cand and not is_all_stopwords(cand):
                return cand, "komisi_detail_agent"

        m = re.search(r"\btop\s+(\d{1,3})\s+saldo\s+komisi\b", low)
        if m:
            return m.group(1), "komisi_top_saldo"
        if re.search(
            r"\btop\s+saldo\s+komisi\b"
            r"|\bsaldo\s+komisi\s+(?:terbesar|tertinggi)\b",
            low,
        ):
            return "5", "komisi_top_saldo"

        m = re.search(r"\btop\s+(\d{1,3})\s+komisi\b", low)
        if m:
            return m.group(1), "komisi_top_komisi"
        if re.search(r"\bkomisi\s+terbesar\b", low):
            return "5", "komisi_top_komisi"

        if re.search(
            r"\bkomisi\s+(?:belum|nol)\s+(?:ada\s+)?(?:dibayar|bayar|kredit)\b",
            low,
        ):
            return None, "komisi_unpaid_no_payment"

        if re.search(r"\bkomisi\s+(?:sudah|lunas)\s+dibayar\b", low):
            return None, "komisi_paid_invoices"

        if re.search(
            r"\bkomisi\s+belum\s+cair\b|\bdaftar\s+komisi\s+belum\s+cair\b",
            low,
        ):
            return None, "komisi_unpaid_compact"

        if re.search(r"\bkomisi\s+(?:sudah\s+cair|lunas)\b", low):
            return None, "komisi_paid_compact"

        if re.search(
            r"\bkomisi\s+(?:per|berdasarkan)\s+agen\s+dan\s+customer\b",
            low,
        ):
            return None, "komisi_by_agent_customer"

        if re.search(
            r"\bkomisi\s+(?:per|berdasarkan)\s+customer\b"
            r"|\brekap\s+komisi\s+(?:per\s+)?customer\b",
            low,
        ):
            return None, "komisi_by_customer"

        if re.search(
            r"\bkomisi\s+(?:per|berdasarkan)\s+tanggal\b"
            r"|\brekap\s+komisi\s+harian\b",
            low,
        ):
            return None, "komisi_by_date"

        if re.search(
            r"\bkomisi\s+(?:semua\s+agen|per\s+agen)\b"
            r"|\brekap\s+komisi\s+(?:per\s+)?agen\b",
            low,
        ):
            return None, "komisi_by_agent"

        if re.search(r"\bkomisi\s+bulan\s+ini\b", low):
            return today_d.strftime("%m-%Y"), "komisi_this_month"
        m_bulan = re.search(
            r"\bkomisi\s+(januari|februari|maret|april|mei|juni|juli|"
            r"agustus|september|oktober|november|desember)\b",
            low, re.I,
        )
        if m_bulan:
            mm = _NLQ_MONTHS.get(m_bulan.group(1).lower())
            if mm:
                return f"{mm:02d}-{today_d.year}", "komisi_this_month"

        if re.search(
            r"\btotal\s+(?:debit|kredit|saldo)\s+komisi\b"
            r"|\btotal\s+komisi\b(?!\s+(?:bulan|per|terbesar|belum|sudah))",
            low,
        ):
            return None, "komisi_totals"

        if re.search(r"\b(?:ringkasan|summary|rekap)\s+komisi\b", low):
            return None, "komisi_summary"
        _komisi_name_m = re.search(
            r"\bkomisi\s+"
            r"(?!belum\b|sudah\b|lunas\b|cair\b|bulan\b|hari\b|"
            r"tahun\b|per\b|semua\b|terbesar\b|top\b|summary\b|"
            r"ringkasan\b|rekap\b|total\b|validasi\b|cek\b|rate\b|"
            r"detail\b|riwayat\b|export\b|download\b|kirim\b|"
            r"reminder\b|naik\b|turun\b|bandingkan\b|perbandingan\b|"
            r"\d)"
            r"([a-z][a-z0-9 .&'/-]+?)\s*$",
            low,
        )
        if _komisi_name_m:
            _komisi_name = clean_name(_strip_entity_prefix(_komisi_name_m.group(1)))
            if _komisi_name and not is_all_stopwords(_komisi_name):
                return _komisi_name, "name"

    # =================================================================
    # 2. PEMBAYARAN MODES
    # =================================================================
    if re.search(
        r"\bberapa\s+(?:jumlah\s+)?pembayaran\s+(?:yang\s+)?masuk\s+hari\s+ini\b",
        low,
    ):
        return None, "today_total"

    if re.search(r"\bpembayaran\s+bulan\s+ini\b", low):
        return None, "month_total"

    _m_bulan_pay = re.search(
        r"\b(?:rekap\s+)?pembayaran\s+"
        r"(januari|februari|maret|april|mei|juni|juli|agustus|"
        r"september|oktober|november|desember)\b",
        low, re.I,
    )
    if _m_bulan_pay:
        _mm = _NLQ_MONTHS.get(_m_bulan_pay.group(1).lower())
        if _mm:
            return f"{_mm:02d}-{today_d.year}", "month_total"

    if re.search(r"\bpembayaran\s+terbesar\b", low):
        return None, "top"

    if re.search(
        r"\b(?:siapa\s+)?agen\s+yang\s+belum\s+bayar\b"
        r"|\bagen\s+belum\s+bayar\b",
        low,
    ):
        return None, "unpaid_agents"

    if re.search(r"\btotal\s+pembayaran\s+(?:per|berdasarkan)\s+agen\b", low):
        return None, "per_agent"

    if re.search(
        r"\b(?:ringkasan|summary)\s+pembayaran\b"
        r"|\btotal\s+pembayaran\s+semua\s+agen\b",
        low,
    ):
        return None, "summary"

    if re.search(
        r"\b(?:daftar|list)\s+pembayaran\b"
        r"|\blaporan\s+pembayaran\s+semua\s+agen\b",
        low,
    ):
        return None, "compact"

    if re.search(r"\brekap\s+pembayaran\s+(?:per|berdasarkan)\s+tanggal\b", low):
        return None, "rekap_tanggal"
    _m_rng = re.search(
        r"\bpembayaran\s+(\d{1,2}[/-]\d{1,2}[/-]\d{4})\s+s\/?d\s+"
        r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})\b",
        low, re.I,
    )
    if _m_rng:
        return _m_rng.group(0).strip(), "rekap_tanggal"

    _m_inv = re.search(
        r"\bpembayaran\s+invoice\s+(INV/[A-Z0-9 _.\-]+?/\d{1,4})\b",
        low, re.I,
    )
    if _m_inv:
        return _m_inv.group(1).upper(), "invoice"

    _pay_name = extract_payment_name(low)
    if _pay_name:
        _is_detail = bool(re.search(r"\b(?:detail|riwayat)\b", low))
        return _pay_name, ("detail" if _is_detail else "name")

    # =================================================================
    # 3. PENJUALAN MODES
    # =================================================================
    if any(t in low for t in ("penjualan", "jualan", "sales")):
        if re.search(
            r"\b(?:bandingkan|perbandingan|compare)\s+penjualan\b"
            r"|\bpenjualan\s+naik\s+atau\s+turun\b",
            low,
        ):
            if re.search(r"\b(bulan|month)\b", low):
                return "month", "compare"
            return "day", "compare"

        m = re.search(
            r"\b(?:info\s+)?batch\s+penjualan\s+([a-z0-9 _/-]+?)\s*$",
            value, re.IGNORECASE,
        )
        if m:
            return " ".join(m.group(1).split()).strip(), "batch"

        if re.search(
            r"\bagen\s+(?:yang\s+)?(?:belum|tanpa|kosong)\s+"
            r"(?:ada\s+)?penjualan\b",
            low,
        ):
            return None, "agen_kosong"

        if re.search(r"\bdaftar\s+agen\s+(?:penjualan)?\b", low):
            return None, "daftar_agen"

        if re.search(
            r"\brekap\s+penjualan\s+(?:per|berdasarkan)\s+(?:produk|barang)\b"
            r"|\bpenjualan\s+(?:per|berdasarkan)\s+(?:produk|barang)\b",
            low,
        ):
            return None, "rekap_produk"

        if re.search(
            r"\brekap\s+penjualan\s+(?:per|berdasarkan)\s+tanggal\b"
            r"|\bpenjualan\s+harian\b",
            low,
        ):
            return None, "rekap_tanggal"

        if re.search(
            r"\brekap\s+penjualan\s+(?:per|berdasarkan)\s+agen\b"
            r"|\bpenjualan\s+(?:per|berdasarkan)\s+agen\b",
            low,
        ):
            return None, "rekap_agen"

        m = re.search(
            r"\btop\s+(\d{1,3})\s+penjualan\b"
            r"|\bpenjualan\s+terbesar(?:\s+(\d{1,3}))?"
            r"|\b(\d{1,3})\s+penjualan\s+terbesar\b",
            low,
        )
        if m:
            return (m.group(1) or m.group(2) or m.group(3) or "5"), "top"

        if re.search(
            r"\b(?:ringkasan|summary)\s+penjualan\b"
            r"|\btotal\s+penjualan\b(?!\s+(?:bulan|kemarin|hari|tahun|per|terbesar))",
            low,
        ):
            return None, "summary"
        
        _penj_name_m = re.search(
            r"\b(?:laporan\s+)?(?:penjualan|jualan|sales)\s+"
            r"(?!hari\b|kemarin\b|kemaren\b|bulan\b|tahun\b|ini\b|"
            r"terbaru\b|per\b|terbesar\b|summary\b|ringkasan\b|"
            r"rekap\b|daftar\b|semua\b|batch\b|naik\b|turun\b|"
            r"bandingkan\b|compare\b|agen\s+yang\b|\d)"
            r"([a-z][a-z0-9 .&'/-]+?)\s*$",
            low,
        )
        if _penj_name_m:
            _penj_name = clean_name(_strip_entity_prefix(_penj_name_m.group(1)))
            if _penj_name and not is_all_stopwords(_penj_name):
                return _penj_name, "name"

    # =================================================================
    # 4. INVOICE DUE MODES
    # =================================================================
    if any(t in low for t in ("invoice", "faktur", "tagihan", "inv/")):
        if re.search(r"\binvoice\s+(?:tanpa|belum\s+ada)\s+jatuh\s+tempo\b", low):
            return None, "tanpa_jatuh_tempo"
        if re.search(
            r"\binvoice\s+(?:overdue|sudah\s+lewat\s+jatuh\s+tempo|lewat\s+jatuh\s+tempo)\b",
            low,
        ):
            return None, "overdue"
        if re.search(r"\binvoice\s+jatuh\s+tempo\s+(?:hari\s+ini|today)\b", low):
            return None, "due_today"
        if re.search(r"\binvoice\s+jatuh\s+tempo\s+bulan\s+ini\b", low):
            return today_d.strftime("%m-%Y"), "bulan_ini"
        m = re.search(
            r"\binvoice\s+jatuh\s+tempo\s+(\d{1,3})\s+hari\b", low,
        )
        if m:
            return m.group(1), "due_soon"
        if re.search(r"\binvoice\s+jatuh\s+tempo\s+minggu\s+ini\b", low):
            return "7", "due_soon"
        if re.search(r"\binvoice\s+jatuh\s+tempo\s*$", low):
            return None, "due_soon"
        if re.search(
            r"\binvoice\s+(?:outstanding|belum\s+lunas|belum\s+dibayar)\b"
            r"|\b(?:outstanding|belum\s+lunas|belum\s+dibayar)\s+invoice\b",
            low,
        ):
            return None, "outstanding"
        _inv_name_m = re.search(
            r"\blaporan\s+(?:faktur|invoice)\s+"
            r"(?:(?:agen|customer|pelanggan)\s+)?"
            r"(?!jatuh\s+tempo|outstanding|overdue|belum\s+lunas|"
            r"sudah\s+dibayar|bulan\s+ini|hari\s+ini|minggu\s+ini|"
            r"tanpa\s+jatuh\s+tempo|terbesar|terbaru|per\s+batch|"
            r"per\s+warna|per\s+status|dengan\s+catatan|status\b)"
            r"([a-zA-Z][a-zA-Z0-9 .&'/-]+?)\s*$",
            low,
        )
        if _inv_name_m:
            _inv_name = _inv_name_m.group(1).strip()
            if _inv_name and not _is_all_stopwords(_inv_name):
                return _inv_name, "invoice_list_agent"

    # =================================================================
    # 5. RANGE
    # =================================================================
    _range_match = re.search(
        r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4})\s*"
        r"(?:sampai(?:\s+dengan)?|s\.?d\.?|hingga|–|to|s/d)\s*"
        r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})\b",
        low, re.I,
    )
    if _range_match:
        start_d = parse_date(_range_match.group(1))
        end_d = parse_date(_range_match.group(2))
        if start_d and end_d and start_d <= end_d:
            return _range_match.group(0).strip(), "range"

    # =================================================================
    # 6. SHIFT / PRODUCT MODES
    # =================================================================
    if re.search(r"\b(per|berdasarkan)\s+shift\b", low):
        if re.search(r"\b(kemarin|kemaren|yesterday)\b", low):
            return "kemarin", "yesterday_shift"
        if re.search(r"\b(hari ini|today|sekarang)\b", low):
            return "hari ini", "today_shift"
        return None, "today_shift"

    if re.search(r"\b(per|berdasarkan)\s+(produk|barang)\b", low):
        if re.search(r"\b(kemarin|kemaren|yesterday)\b", low):
            return "kemarin", "yesterday_product"
        if re.search(r"\b(hari ini|today|sekarang)\b", low):
            return "hari ini", "today_product"
        return None, "today_product"

    # =================================================================
    # 7. RELATIVE TIME
    # =================================================================
    if re.search(r"\b(kemarin|kemaren|yesterday)\b", low):
        return "kemarin", "yesterday"
    if re.search(r"\b(hari ini|today|sekarang|saat ini)\b", low):
        return "hari ini", "today"

    m = re.search(r"\b(\d+)\s+bulan(?:\s+yang)?\s+lalu\b", low)
    if m:
        try:
            months_ago = max(int(m.group(1)), 1)
        except (TypeError, ValueError):
            months_ago = 1
        month_index = today_d.year * 12 + (today_d.month - 1) - months_ago
        target_year, target_month_zero = divmod(month_index, 12)
        return f"{target_month_zero + 1:02d}-{target_year:04d}", "month"
    if re.search(r"\bbulan(?:\s+yang)?\s+lalu\b", low):
        month_index = today_d.year * 12 + (today_d.month - 1) - 1
        target_year, target_month_zero = divmod(month_index, 12)
        return f"{target_month_zero + 1:02d}-{target_year:04d}", "month"

    m = re.search(
        r"\b(\d{1,3})\s+hari\s+(?:yang\s+)?(?:lalu|ke\s*belakang|terakhir)\b", low,
    )
    if m:
        try:
            n = int(m.group(1))
            if 1 <= n <= 365:
                return str(n), "last_days"
        except (TypeError, ValueError):
            pass

    # =================================================================
    # 8. ABSOLUTE DATE
    # =================================================================
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", low)
    if m:
        try:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1 <= d <= 31 and 1 <= mo <= 12:
                return f"{d:02d}-{mo:02d}-{y:04d}", "date"
        except ValueError:
            pass

    m = re.search(
        r"(?:tanggal\s+)?(\d{1,2})\s+"
        r"(januari|februari|maret|april|mei|juni|juli|agustus|"
        r"september|oktober|november|desember|"
        r"jan|feb|mar|apr|jun|jul|agu|ags|sep|okt|nov|des)"
        r"(?:\s+(\d{4}))?\b",
        low,
    )
    if m:
        day = int(m.group(1))
        month = _NLQ_MONTHS.get(m.group(2).lower())
        year = m.group(3)
        if month and 1 <= day <= 31:
            if year:
                return f"{day:02d}-{month:02d}-{year}", "date"
            return f"{day:02d}-{month:02d}-{today_d.year:04d}", "date"

    # =================================================================
    # 9. DAY (tanggal N)
    # =================================================================
    m = re.search(r"\btanggal\s+(\d{1,2})\b", low)
    if m:
        try:
            day = int(m.group(1))
            if 1 <= day <= 31:
                if re.search(r"\b(?:jatuh\s+tempo|due)\b", low):
                    return str(day), "due_day"
                return str(day), "day"
        except ValueError:
            pass

    # =================================================================
    # 10. LATEST
    # =================================================================
    m = re.search(r"\b(\d{1,3})\s+data\b", low)
    if m:
        return m.group(1), "latest"
    if re.search(r"\b(?:data\s+)?terakhir\b", low):
        return "5", "latest"

    # =================================================================
    # 11. MONTH / YEAR
    # =================================================================
    m = re.search(r"\bbulan\s+(\d{1,2})[/-](\d{4})\b", low)
    if m:
        try:
            mm = int(m.group(1))
            if 1 <= mm <= 12:
                return f"{mm:02d}-{m.group(2)}", "month"
        except ValueError:
            pass

    m = re.search(r"\btahun\s+(\d{4})\b", low)
    if m:
        return m.group(1), "year"

    # =================================================================
    # 12. "bulan ini"
    # =================================================================
    if re.search(r"\b(?:bulan\s+ini|this\s+month)\b", low):
        return today_d.strftime("%m-%Y"), "month"

    # =================================================================
    # 13. PIUTANG
    # =================================================================
    if is_piutang_summary(low):
        return None, "summary"
    if is_piutang_compact(low):
        return None, "compact"
    _piutang_name = extract_piutang_name(low)
    if _piutang_name:
        if re.match(r"^(?:laporan|report|lapor)\b", low):
            return _piutang_name, "name"
        return _piutang_name, "drill_down"

    # =================================================================
    # 14. PENAGIHAN NAME
    # =================================================================
    _m_penagihan_name = re.search(
        r"\b(?:penagihan|tagihan)\s+"
        r"(?!overdue\b|hari\b|kemarin\b|minggu\b|bulan\b|tahun\b|"
        r"tanpa\b|dengan\b|sudah\b|belum\b|batch\b|prioritas\b|"
        r"semua\b|compact\b|snapshot\b|list\b|daftar\b|"
        r"total\b|ringkasan\b|rekap\b|"
        r"validasi\b|kirim\b|reminder\b|detail\b|download\b|export\b|"
        r"hijau\b|pink\b|biru\b|merah\b|kuning\b|orange\b|ungu\b|"
        r"\d)"
        r"([a-z][a-z0-9 .&'/-]+?)\s*$",
        low, re.I,
    )    
    if _m_penagihan_name:
        _candidate_pen = clean_name(_strip_entity_prefix(_m_penagihan_name.group(1)))
        if _candidate_pen and not is_all_stopwords(_candidate_pen):
            return _candidate_pen, "name"
    # =================================================================
    # 15. KETERANGAN AGEN
    # =================================================================
    if any(k in low for k in ("keterangan", "tunggakan", "peringatan")):
        m = re.search(
            r"\bdetail\s+keterangan\s+(?:agen\s+)?([a-z][a-z0-9 .&'/-]+?)\s*$",
            low,
        )
        if m:
            cand = clean_name(m.group(1))
            if cand and not is_all_stopwords(cand):
                return cand, "keterangan_agen_detail"

        m = re.search(
            r"\bketerangan\s+agen\s+(?:warna\s+)?"
            r"(hijau|pink|biru|merah|kuning|orange|ungu)\b",
            low,
        )
        if m:
            return m.group(1).lower(), "keterangan_agen_by_color"

        if re.search(r"\bagen\s+cash\s+naik\s+peringatan\b", low):
            return None, "keterangan_agen_escalated"
        if re.search(r"\bagen\s+invoice\s+baru\s+belum\s+lunas\b", low):
            return None, "keterangan_agen_triggered"
        if re.search(r"\bkirim\s+(?:reminder|peringatan)\b", low):
            return None, "keterangan_agen_send_reminder"
        if re.search(r"\bkirim\s+rekap\s+keterangan\b|\breminder\s+keterangan\b", low):
            return None, "keterangan_agen_send_recap"
        if re.search(r"\brekap\s+keterangan\b|\bketerangan\s+per\s+status\b", low):
            return None, "keterangan_agen_rekap_status"
        if re.search(r"\bringkasan\s+keterangan\b|\bsummary\s+peringatan\b", low):
            return None, "keterangan_agen_summary"
        if re.search(r"\bagen\s+(?:lewat\s+jatuh\s+tempo|overdue\s+3\s+hari)\b", low):
            return None, "keterangan_agen_overdue"
        if re.search(r"\btop\s+tunggakan(?:\s+agen)?\b|\bagen\s+tunggakan\s+terbesar\b", low):
            return None, "keterangan_agen_top_arrears"
        if re.search(r"\bagen\s+(?:tanpa\s+tunggakan|bersih)\b", low):
            return None, "keterangan_agen_without_arrears"
        if re.search(r"\bagen\s+(?:ada\s+)?tunggakan\b", low):
            return None, "keterangan_agen_with_arrears"
        if re.search(r"\bketerangan\s+agen\s+per\s+termin\b", low):
            return None, "keterangan_agen_by_termin"
        if re.search(r"\bbandingkan\s+keterangan\b", low):
            return None, "keterangan_agen_compare"
        m = re.search(r"\bagen\s+(peringatan|lancar|cash\s+cpb)\b", low)
        if m:
            return m.group(1).upper(), "keterangan_agen_by_status"
        if re.search(
            r"\blaporan\s+keterangan\b|\bketerangan\s+agen\b|\bstatus\s+agen\b",
            low,
        ):
            return None, "keterangan_agen_list"
        if re.search(r"\bketerangan\s+agen\s+per\s+termin\b", low):
            return None, "keterangan_agen_by_termin"
        if re.search(r"\bbandingkan\s+keterangan\b", low):
            return None, "keterangan_agen_compare"

        m = re.search(r"\bagen\s+(peringatan|lancar|cash\s+cpb)\b", low)
        if m:
            return m.group(1).upper(), "keterangan_agen_by_status"

        if re.search(
            r"\blaporan\s+keterangan\b|\bketerangan\s+agen\b|\bstatus\s+agen\b",
            low,
        ):
            return None, "keterangan_agen_list"

    return None, None


# ============================================================
# [FIND-FILTERS-SIGNATURE]
# ============================================================
def find_filters(
    text: str,
    entity: str | None = None,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """..."""
    del entity
    db_filters: dict[str, Any] = {}
    try:
        from src.services.intent_registry import get_registry as _get_reg
        _db = _get_reg().get_filters(text) or {}
        if _db:
            db_filters = dict(_db)
    except Exception: 
        pass

    static_filters = dict(_regex_parse_nlq(text, today=today).get("filters") or {})
    if "nama_customer" in db_filters:
        db_filters["nama_customer"] = _strip_trailing_period(
            db_filters["nama_customer"],
        )
    if "nama_customer" in static_filters:
        static_filters["nama_customer"] = _strip_trailing_period(
            static_filters["nama_customer"],
        )
    
    if "nama_customer" in db_filters and _is_generic_name_phrase(
        db_filters["nama_customer"]
    ):
        db_filters.pop("nama_customer", None)
    if "nama_customer" in static_filters and _is_generic_name_phrase(
        static_filters["nama_customer"]
    ):
        static_filters.pop("nama_customer", None)

    _custom_filters = parse_invoice_custom_range(text)
    if _custom_filters:
        static_filters["start_date"] = _custom_filters["start"]
        static_filters["end_date"]   = _custom_filters["end"]
        static_filters.pop("q", None)
    if not db_filters:
        return static_filters

    merged = dict(static_filters)
    merged.update(db_filters)
    return merged

# ============================================================
# NLQ Parsing
# ============================================================
def _regex_parse_nlq(
    query: str,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    if not isinstance(query, str):
        raise ValueError("NLQ harus berupa teks")
    text = " ".join(query.strip().lower().split())
    text = re.sub(r"\b(\w+)(?:\s+\1)+\b", r"\1", text)
    result: dict[str, Any] = {
        "parameter": None,
        "parameter_type": None,
        "filters": {},
    }
    if not text:
        return result

    base = today or date.today()
    filters: dict[str, Any] = result["filters"]
    preset_patterns = (
        (r"\b(?:minggu ini|this week)\b", "this_week"),
        (r"\b(?:minggu lalu|minggu kemarin|last week)\b", "last_week"),
        (r"\b(?:bulan ini|this month)\b", "this_month"),
        (r"\b(?:bulan lalu|bulan kemarin|last month)\b", "last_month"),
        (r"\b(?:tahun ini|this year)\b", "this_year"),
        (r"\b(?:tahun lalu|tahun kemarin|last year)\b", "last_year"),
    )
    for pattern, preset in preset_patterns:
        if re.search(pattern, text):
            filters["date_preset"] = preset
            break

    range_match = re.search(
        r"\b(?:dari\s+)?(?:tanggal\s+)?"
        r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})\s*"
        r"(?:sampai(?:\s+dengan)?|s\.?d\.?|hingga|–|to)\s*"
        r"(?:tanggal\s+)?(\d{1,2}[/-]\d{1,2}[/-]\d{4})\b",
        text,
        re.I,
    )
    if range_match:
        start, end = (parse_date(value) for value in range_match.groups())
        if start is None or end is None:
            raise ValueError("Tanggal pada rentang NLQ tidak valid")
        if start > end:
            raise ValueError("Tanggal awal rentang NLQ melebihi tanggal akhir")
        filters["start_date"] = start.isoformat()
        filters["end_date"] = end.isoformat()
    elif "date_preset" not in filters:
        numeric_date = re.search(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4})\b", text)
        month_name_date = re.search(
            r"\b(?:tanggal\s+)?(\d{1,2})\s+"
            r"(januari|februari|maret|april|mei|juni|juli|agustus|"
            r"september|oktober|november|desember|jan|feb|mar|apr|jun|"
            r"jul|agu|ags|sep|okt|nov|des)"
            r"(?:\s+(\d{4}))?\b",
            text,
        )
        if numeric_date:
            parsed_date = parse_date(numeric_date.group(1))
            if parsed_date is None:
                raise ValueError("Tanggal pada NLQ tidak valid")
            result["parameter"] = parsed_date.isoformat()
            result["parameter_type"] = PERIOD_DATE
        elif month_name_date:
            day = int(month_name_date.group(1))
            month = _NLQ_MONTHS[month_name_date.group(2)]
            year = int(month_name_date.group(3) or base.year)
            try:
                parsed_date = date(year, month, day)
            except ValueError as exc:
                raise ValueError("Tanggal pada NLQ tidak valid") from exc
            result["parameter"] = parsed_date.isoformat()
            result["parameter_type"] = PERIOD_DATE

    if result["parameter_type"] is None and not filters.get("start_date"):
        if re.search(r"\b(?:hari ini|today|sekarang|saat ini)\b", text):
            result["parameter"] = base.isoformat()
            result["parameter_type"] = PERIOD_TODAY
        elif re.search(r"\b(?:kemarin|kemaren|yesterday)\b", text):
            result["parameter"] = (base - timedelta(days=1)).isoformat()
            result["parameter_type"] = PERIOD_YESTERDAY
        else:
            due_soon = re.search(
                r"\b(?:jatuh\s+tempo|tempo|tenggang)\s+"
                r"(?:dalam|sebentar\s+lagi)\s+(\d{1,3})\s*hari\b",
                text,
            )
            days_match = re.search(
                r"\b(?:dalam|selama)\s+(\d{1,3})\s*hari\b|"
                r"\b(\d{1,3})\s*hari\s+(?:terakhir|ke\s*belakang|kebelakang)\b",
                text,
            )
            if due_soon:
                days = int(due_soon.group(1))
                if days < 1:
                    raise ValueError("Jumlah hari pada NLQ harus lebih besar dari nol")
                result["parameter"] = str(days)
                result["parameter_type"] = PERIOD_DUE_SOON
            elif days_match:
                days = int(days_match.group(1) or days_match.group(2))
                if not 1 <= days <= 365:
                    raise ValueError("Rentang hari NLQ harus antara 1 dan 365")
                result["parameter"] = str(days)
                result["parameter_type"] = PERIOD_LAST_DAYS

    month_match = re.search(r"\bbulan\s+(\d{1,2})[/-](\d{4})\b", text)
    year_match = re.search(r"\btahun\s+(\d{4})\b", text)
    if result["parameter_type"] is None and not filters.get("date_preset"):
        if month_match:
            month = int(month_match.group(1))
            if not 1 <= month <= 12:
                raise ValueError("Bulan pada NLQ harus antara 1 dan 12")
            result["parameter"] = f"{month:02d}-{month_match.group(2)}"
            result["parameter_type"] = PERIOD_MONTH
        elif year_match:
            result["parameter"] = year_match.group(1)
            result["parameter_type"] = PERIOD_YEAR
        elif re.search(r"\b(?:data\s+)?(?:terakhir|terbaru)\b", text):
            latest_match = re.search(r"\b(\d{1,3})\s+data\b", text)
            result["parameter"] = latest_match.group(1) if latest_match else "5"
            result["parameter_type"] = PERIOD_LATEST

    if re.search(r"\bbelum\s+(?:lunas|dibayar|terbayar|bayar)\b", text):
        filters["hanya_belum_lunas"] = True
    elif re.search(r"\b(?:sudah|telah)\s+lunas\b|\blunas\b", text):
        filters["status"] = "LUNAS"
    elif status_match := re.search(
        r"\bstatus\s+(?:invoice\s+|transaksi\s+|piutang\s+|komisi\s+)?"
        r"(belum\s+lunas|lunas|pending|tertunda|dibayar|belum\s+dibayar|"
        r"peringatan|lancar|cash|cpb|overdue)\b",
        text,
    ):
        filters["status"] = status_match.group(1).upper()

    if re.search(r"\b(?:tanpa|belum ada)\s+pembayaran\b", text):
        filters["hanya_tanpa_pembayaran"] = True
    elif re.search(r"\b(?:ada|memiliki)\s+pembayaran\b|\bsudah\s+dibayar\b", text):
        filters["has_payment"] = True

    amount_pattern = (
        r"(?:rp\s*)?([\d.,]+(?:\s*(?:miliar|milyar|juta|jt|ribu|rb))?)"
    )
    payment_min = re.search(
        r"\b(?:pembayaran|bayar)\s+(?:di\s*atas|lebih\s*dari|min(?:imal)?|>)\s*"
        + amount_pattern,
        text,
    )
    payment_max = re.search(
        r"\b(?:pembayaran|bayar)\s+(?:di\s*bawah|kurang\s*dari|max(?:imal)?|<)\s*"
        + amount_pattern,
        text,
    )
    if payment_min:
        filters["min_pembayaran"] = to_number(payment_min.group(1))
    if payment_max:
        filters["max_pembayaran"] = to_number(payment_max.group(1))
    if not payment_min and not payment_max:
        min_match = re.search(
            r"\b(?:di\s*atas|lebih\s*dari|min(?:imal)?|>)\s*" + amount_pattern,
            text,
        )
        max_match = re.search(
            r"\b(?:di\s*bawah|kurang\s*dari|max(?:imal)?|<)\s*" + amount_pattern,
            text,
        )
        if min_match:
            filters["min_outstanding"] = to_number(min_match.group(1))
        if max_match:
            filters["max_outstanding"] = to_number(max_match.group(1))

    # [FIX-T10/T12] warna kanonik; dukung prefix "warna"/"invoice"/"penagihan"/"tagihan"
    for color in _KNOWN_COLORS:
        if (
            re.search(rf"\bwarna\s+{re.escape(color)}\b", text)
            or re.search(
                rf"\b(?:invoice|penagihan|tagihan|faktur)\s+{re.escape(color)}\b",
                text,
            )
        ):
            filters["warna"] = color
            break

    batch_match = re.search(r"\bbatch\s+(\d{1,4})\b", text)
    if batch_match:
        try:
            filters["batch_index"] = int(batch_match.group(1))
        except (TypeError, ValueError):
            pass

    sales_match = re.search(
        r"\bsales\s+([a-z][a-z .'-]{1,40}?)"
        r"(?=\s+(?:hari|tanggal|bulan|tahun|shift|status|$))",
        text, re.I,
    )
    if sales_match:
        cand = clean_name(sales_match.group(1))
        if cand and not is_all_stopwords(cand):
            filters["sales"] = cand

    if re.search(r"\b(?:dengan\s+catatan|ada\s+catatan|punya\s+catatan)\b", text):
        filters["has_note"] = True
    elif re.search(r"\b(?:tanpa\s+catatan|tidak\s+ada\s+catatan|no\s+note)\b", text):
        filters["has_note"] = False

    if re.search(
        r"\b(?:sudah\s+dikirim\s+reminder|sudah\s+direminder|reminder\s+terkirim"
        r"|sudah\s+diingatkan|telah\s+diingatkan)\b",
        text,
    ):
        filters["reminder_terkirim"] = True
    elif re.search(
        r"\b(?:belum\s+dikirim\s+reminder|belum\s+direminder"
        r"|belum\s+diingatkan|tidak\s+pernah\s+diingatkan)\b",
        text,
    ):
        filters["reminder_terkirim"] = False

    if re.search(r"\b(?:tanpa|belum\s+ada|tidak\s+ada)\s+jatuh\s+tempo\b", text):
        filters["tanpa_jatuh_tempo"] = True
    elif re.search(r"\b(?:dengan|ada|punya|sudah\s+ada)\s+jatuh\s+tempo\b", text):
        filters["has_due_date"] = True
    if re.search(
        r"\b(?:sudah\s+dibayar\s+sebagian|dibayar\s+sebagian"
        r"|partially\s+paid|bayar\s+sebagian)\b",
        text,
    ):
        filters["partially_paid"] = True

    if re.search(
        r"\b(?:penagihan|tagihan)\s+(?:belum\s+dibayar|nol\s+pembayaran)\b",
        text,
    ):
        filters["hanya_tanpa_pembayaran"] = True

    extracted_patterns = (
        (r"\bshift\s+(?:s\s*)?(\d)\b", "shift", lambda value: f"S{value}"),
        (r"\bmesin\s+(?:m\s*)?(\d)\b", "mesin", lambda value: f"M{value}"),
        (
            r"\b(?:mobil|kendaraan|no\.?\s*mobil|nomor\s*mobil)\s+"
            r"([a-z]{1,2}[ .]?\s*\d{1,4}\s*[a-z]{0,3})\b",
            "mobil",
            lambda value: value.strip().upper(),
        ),
        (
            r"\b(?:supir|driver)\s+([a-z][a-z .']{1,40}?)"
            r"(?=\s+(?:mobil|kendaraan|shift|produk|barang|tanggal|hari|"
            r"bulan|tahun|status|$))",
            "supir",
            lambda value: value.strip(),
        ),
        (
            r"\b(?:produk|barang)\s+([a-z0-9][a-z0-9 .&'/-]{1,50}?)"
            r"(?=\s+(?:mobil|kendaraan|supir|driver|shift|tanggal|hari|"
            r"bulan|tahun|status|$))",
            "produk",
            lambda value: value.strip(),
        ),
        (
            r"\bsub\s*[- ]?agen\s+([a-z0-9 .&'/-]+?)"
            r"(?=\s+(?:di|periode|bulan|tahun|hari|tanggal|status|$))",
            "sub_agent",
            lambda value: value.strip(),
        ),
        (
            r"\b(?:customer|pelanggan|agen|agent)\s+(?:bernama\s+)?"
            r"([a-z0-9][a-z0-9 .&'/-]*?)"
            r"(?=(?:\s+(?:yang|yg|dan|atau|dengan|periode|bulan|tahun|hari|"
            r"tanggal|status|belum|sudah|mobil|kendaraan|supir|driver|"
            r"shift|produk|barang|diatas|dibawah|lebih|kurang|"
            r"min(?:imal)?|maksimal|urutkan|sort)\b|$))",
            "nama_customer",
            lambda value: value.strip(" ."),
        ),
    )
    for pattern, key, transform in extracted_patterns:
        match = re.search(pattern, text, re.I)
        if match:
            value = transform(match.group(1))
            if value:
                filters[key] = value

    if re.search(r"\b(?:urutkan|sort|sortir)\s+(?:berdasarkan\s+)?"
                 r"(?:tanggal|date)\b", text):
        filters["sort_by"] = "tanggal"
    elif re.search(r"\b(?:urutkan|sort|sortir)\s+(?:berdasarkan\s+)?"
                   r"(?:piutang|outstanding)\b", text):
        filters["sort_by"] = "outstanding"
    elif re.search(r"\b(?:urutkan|sort|sortir)\s+(?:berdasarkan\s+)?"
                   r"(?:sisa(?:\s+tagihan)?)\b", text):
        # [FIX-T12] penagihan skenario 10 `sort_by=sisa`
        filters["sort_by"] = "sisa"
    elif re.search(r"\b(?:urutkan|sort|sortir)\s+(?:berdasarkan\s+)?"
                   r"(?:total|invoice)\b", text):
        filters["sort_by"] = "total_invoice"
    if re.search(r"\b(?:desc|descending|menurun|besar\s+ke\s+kecil)\b", text):
        filters["sort_dir"] = "desc"
    elif re.search(r"\b(?:asc|ascending|menaik|kecil\s+ke\s+besar)\b", text):
        filters["sort_dir"] = "asc"

    page_match = re.search(r"\b(?:halaman|page)\s+(\d{1,3})\b", text)
    size_match = re.search(r"\b(\d{1,3})\s+per\s+halaman\b", text)
    if page_match:
        filters["page"] = max(int(page_match.group(1)), 1)
    if size_match:
        filters["page_size"] = max(int(size_match.group(1)), 1)

    has_nlq_constraint = bool(
        result["parameter_type"]
        or any(key != "q" for key in filters)
    )
    _search_verb = re.search(
        r"\b(?:cari|temukan|search|telusuri)\s+(.+)$",
        text, re.IGNORECASE,
    )
    if not has_nlq_constraint and _search_verb:
        candidate = _search_verb.group(1).strip(" .,;:")
        if candidate and not is_all_stopwords(candidate):
            filters["q"] = candidate
    return result


def parse_natural_language_query(
    query: str,
    *,
    today: date | None = None,
    use_claude: bool | None = None,
    claude_resolver: ClaudeQueryResolver | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    regex_result = _regex_parse_nlq(query, today=today)

    if use_claude is None:
        use_claude = _claude_available()
    if not use_claude:
        return regex_result

    resolver = claude_resolver or _get_default_claude_resolver()
    claude_result = resolver.resolve(query, context=context)

    if not claude_result:
        return regex_result

    merged_param_type = claude_result.get("parameter_type") or regex_result.get("parameter_type")
    merged_param = claude_result.get("parameter") or regex_result.get("parameter")

    if merged_param_type not in ALL_PERIODS:
        merged_param_type = regex_result.get("parameter_type")
    if merged_param_type == PERIOD_DATE and merged_param:
        parsed = parse_date(merged_param)
        if parsed:
            merged_param = parsed.isoformat()

    regex_filters = dict(regex_result.get("filters") or {})
    claude_filters = dict(claude_result.get("filters") or {})
    merged_filters = dict(regex_filters)
    merged_filters.update(claude_filters)

    return {
        "parameter": merged_param,
        "parameter_type": merged_param_type,
        "filters": merged_filters,
    }


# ============================================================
# Column Mapping & Advanced Filter Applier
# ============================================================
@dataclass(frozen=True)
class ColumnMap:
    date: str = COL_DATE
    due: str | None = COL_DUE
    sheet: str | None = COL_SHEET
    sub_agent: str | None = None
    agent: str | None = COL_AGENT
    status: str | None = COL_STATUS
    outstanding: str | None = COL_OUTSTANDING
    total_invoice: str | None = COL_TOTAL_INVOICE
    payment: str | None = COL_PAYMENT
    piutang: str | None = COL_PIUTANG
    sisa: str | None = COL_SISA
    saldo: str | None = COL_SALDO
    invoice_count: str | None = COL_INVOICE_COUNT
    no_inv: str | None = COL_NO_INV
    customer: str | None = "nama_customer"
    product: str | None = COL_PRODUK
    vehicle: str | None = COL_MOBIL
    driver: str | None = COL_SUPIR
    shift: str | None = COL_SHIFT
    color: str | None = COL_COLOR
    batch: str | None = COL_BATCH
    batch_seq: str | None = COL_BATCH_SEQ
    batch_index: str | None = COL_BATCH_INDEX
    sales: str | None = COL_SALES
    note: str | None = COL_NOTE
    rate: str | None = COL_RATE
    reminder: str | None = COL_REMINDER
    mesin: str | None = COL_MESIN
    ambil_kirim: str | None = COL_AMBIL_KIRIM
    hari_lewat: str | None = COL_HARI_LEWAT
    keterangan: str | None = None
    rit: str | None = None
    jam: str | None = None
    satuan: str | None = None
    selisih: str | None = None


def _get(row: dict[str, Any], key: str | None) -> Any:
    if not key:
        return None
    return row.get(key)


def _first_filter(filters: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in filters and filters[key] is not None and filters[key] != "":
            return filters[key]
    return None


def _as_bool(value: Any, *, name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "ya", "on"}:
            return True
        if lowered in {"false", "0", "no", "tidak", "off"}:
            return False
    raise ValueError(f"Nilai {name} harus berupa boolean")


def _optional_number(filters: dict[str, Any], *keys: str) -> float | None:
    value = _first_filter(filters, *keys)
    if value is None:
        return None
    parsed = to_number(value)
    if parsed is None:
        raise ValueError(f"Nilai {keys[0]} harus berupa angka")
    return parsed


def _row_in_period(
    row: dict[str, Any],
    period: Period,
    col: ColumnMap,
    *,
    sheet_day: Callable[[str], int | None] = day_from_sheet_name,
) -> bool:
    if period.kind == PERIOD_LATEST or period.kind == PERIOD_NAME:
        return True

    if period.day is not None:
        if col.due:
            d = parse_date(_get(row, col.due))
            if d and d.day == period.day:
                return True
        if col.sheet:
            sheet_name = str(_get(row, col.sheet) or "")
            if sheet_day(sheet_name) == period.day:
                return True
        return False

    if not period.is_bounded:
        return True

    if period.is_due_aware:
        if not col.due:
            return False
        d = parse_date(_get(row, col.due))
        return bool(d and period.start <= d <= period.end)

    d = parse_date(_get(row, col.date))
    if d and period.start <= d <= period.end:
        return True
    if col.sheet:
        sheet_name = str(_get(row, col.sheet) or "")
        day = sheet_day(sheet_name)
        if day is not None:
            try:
                fake = date(period.start.year, period.start.month, day)
                return period.start <= fake <= period.end
            except ValueError:
                return False
    return False


def _match_mobil_multi(
    row: dict[str, Any],
    col: ColumnMap,
    query: Any,
) -> bool:
    parts = split_multi_value(query)
    if not parts:
        return True
    candidate_cols = (col.vehicle, col.driver)
    candidates: list[str] = []
    for key in candidate_cols:
        if not key:
            continue
        raw = _get(row, key)
        if raw in (None, ""):
            continue
        candidates.append(plate_norm(raw))
    if not candidates:
        return False
    for part in parts:
        target = plate_norm(part)
        if target and any(target in c for c in candidates):
            return True
    return False


def filter_rows(
    rows: Sequence[dict[str, Any]],
    *,
    filters: dict[str, Any] | None,
    period: Period,
    col: ColumnMap,
    search_columns: Sequence[str] = (),
    sheet_day: Callable[[str], int | None] = day_from_sheet_name,
) -> list[dict[str, Any]]:
    """Filter baris menggabungkan Global Search, Filter Builder, dan Periode."""
    f = dict(filters or {})
    out: list[dict[str, Any]] = []

    adv_filter_raw = _first_filter(f, "advanced_filter", "filter_builder")
    filter_group = parse_filter_group(adv_filter_raw) if adv_filter_raw is not None else None
    if filter_group is not None:
        validate_filter_group(filter_group, rows)

    search_q = _first_filter(f, "q", "search")
    sub_q = _first_filter(f, "sub_agent", "sub_agen")
    name_q = _first_filter(
        f, "nama_customer", "customer", "nama_agen", "agen", "sheet",
    )
    produk_q = _first_filter(f, "produk", "nama_product", "nama_produk")
    mobil_q = _first_filter(f, "mobil", "nomor_mobil", "kendaraan")
    supir_q = _first_filter(f, "supir", "driver", "supir_kenek")
    shift_q = _first_filter(f, "shift")
    keterangan_q = _first_filter(f, "keterangan", "keterangan_q")
    mesin_q = _first_filter(f, "mesin")
    ambil_kirim_q = _first_filter(f, "ambil_kirim")
    status_q = _first_filter(
        f, "status", "status_transaksi", "status_piutang", "status_komisi",
        "status_invoice",
    )
    if status_q is not None:
        _status_norm = norm(status_q)
        if _status_norm in {"semua", "all", "*"}:
            status_q = None
    warna_q = _first_filter(f, "warna", "color", "warna_kertas")
    batch_id_q = _first_filter(f, "batch", "batch_id")
    batch_index_q = _first_filter(f, "batch_index", "batch_seq")
    sales_q = _first_filter(f, "sales", "nama_sales", "sales_name")
    note_q = _first_filter(f, "has_note", "with_note", "ada_catatan")
    note_text_q = _first_filter(f, "catatan", "note_text")
    reminder_q = _first_filter(f, "reminder_terkirim", "reminded", "has_reminder")
    rate_q = _first_filter(f, "rate")
    inv_q = _first_filter(f, "invoice_id", "no_inv", "record_id")
    tanpa_jatuh_tempo_q = _first_filter(f, "tanpa_jatuh_tempo", "no_due_date")
    has_due_date_q = _first_filter(f, "has_due_date")
    partially_paid_q = _first_filter(f, "partially_paid")

    unpaid_raw = _first_filter(f, "hanya_belum_lunas", "unpaid")
    no_payment_raw = _first_filter(f, "hanya_tanpa_pembayaran", "no_payment")
    has_payment_raw = _first_filter(f, "has_payment")
    only_unpaid = _as_bool(unpaid_raw, name="hanya_belum_lunas") if unpaid_raw is not None else False
    only_no_payment = _as_bool(no_payment_raw, name="hanya_tanpa_pembayaran") if no_payment_raw is not None else False

    min_out = _optional_number(f, "min_outstanding", "min_piutang")
    max_out = _optional_number(f, "max_outstanding", "max_piutang")
    min_total = _optional_number(f, "min_total_invoice")
    max_total = _optional_number(f, "max_total_invoice")
    min_pay = _optional_number(f, "min_pembayaran")
    max_pay = _optional_number(f, "max_pembayaran")
    min_saldo = _optional_number(f, "min_saldo", "min_komisi")
    max_saldo = _optional_number(f, "max_saldo", "max_komisi")
    min_sisa = _optional_number(f, "min_sisa_piutang")
    max_sisa = _optional_number(f, "max_sisa_piutang")
    min_rate = _optional_number(f, "min_rate")
    max_rate = _optional_number(f, "max_rate")
    hari_lewat_q = _optional_number(f, "hari_lewat", "overdue_days")
    rit_q = _optional_number(f, "rit")
    jam_q = _first_filter(f, "jam")
    satuan_q = _first_filter(f, "satuan")

    for row in rows:
        if filter_group and not filter_group.evaluate(row):
            continue

        if search_q:
            columns = search_columns or tuple(row.keys())
            if not search_any((_get(row, column) for column in columns), search_q):
                continue
        if sub_q and col.sub_agent:
            if not search_values_multi(_get(row, col.sub_agent), sub_q):
                continue
        if name_q:
            candidates = [
                _get(row, key)
                for key in (col.customer, col.agent, col.sheet, col.sub_agent)
                if key
            ]
            if not search_any_multi(candidates, name_q):
                continue
        if produk_q and col.product:
            if not search_values_multi(_get(row, col.product), produk_q):
                continue
        if mobil_q:
            if not _match_mobil_multi(row, col, mobil_q):
                continue
        if supir_q and col.driver:
            if not search_values_multi(_get(row, col.driver), supir_q):
                continue
        if shift_q and col.shift:
            if not search_values_multi(_get(row, col.shift), shift_q):
                continue
        if keterangan_q and col.keterangan:
            if not search_values_multi(
                _get(row, col.keterangan), keterangan_q
            ):
                continue
        if mesin_q and col.mesin:
            if not search_values_multi(_get(row, col.mesin), mesin_q):
                continue
        if rit_q is not None and col.rit:
            n = to_number(_get(row, col.rit))
            if n is None or n < rit_q:
                continue
        if jam_q and col.jam:
            if not search_values_multi(_get(row, col.jam), jam_q):
                continue
        if satuan_q and col.satuan:
            if not search_values_multi(_get(row, col.satuan), satuan_q):
                continue
        if ambil_kirim_q and col.ambil_kirim:
            if not search_values(_get(row, col.ambil_kirim), ambil_kirim_q):
                continue
        if warna_q and col.color:
            if not search_values_multi(_get(row, col.color), warna_q):
                continue
        if batch_id_q:
            hay = " | ".join(filter(None, [
                str(_get(row, col.batch) or ""),
                str(_get(row, col.batch_seq) or ""),
                str(_get(row, col.batch_index) or ""),
            ]))
            if not search_values(hay, batch_id_q):
                continue
        if batch_index_q is not None:
            hay = " | ".join(filter(None, [
                str(_get(row, col.batch_index) or ""),
                str(_get(row, col.batch_seq) or ""),
            ]))
            if not search_values(hay, batch_index_q):
                continue
        if sales_q and col.sales:
            if not search_values_multi(_get(row, col.sales), sales_q):
                continue
        if note_q is not None and col.note:
            want_note = _as_bool(note_q, name="has_note")
            raw_note = _get(row, col.note)
            has_note = raw_note not in (None, "") and str(raw_note).strip() not in {"-", "–"}
            if has_note != want_note:
                continue
        # [FIX-T12] catatan sebagai text search
        if note_text_q and col.note:
            if not search_values_multi(_get(row, col.note), note_text_q):
                continue
        if reminder_q is not None and col.reminder:
            want = _as_bool(reminder_q, name="reminder_terkirim")
            raw = _get(row, col.reminder)
            if isinstance(raw, bool):
                got = raw
            else:
                got = str(raw).strip().lower() in _CLAUDE_TRUE_TOKENS if raw not in (None, "") else False
            if got != want:
                continue
        # [FIX-T12] rate exact match (jika bukan min/max)
        if rate_q is not None and col.rate:
            target = to_number(rate_q)
            n = to_number(_get(row, col.rate))
            if n is None or target is None or n != target:
                continue
        if inv_q:
            hay = " | ".join(filter(None, [
                str(_get(row, col.no_inv) or ""),
                str(_get(row, col.record_id) or ""),
                str(_get(row, "invoice_id") or ""),
            ]))
            if not search_values(hay, inv_q):
                continue

        if status_q and col.status:
            if norm(_get(row, col.status)) != norm(status_q):
                continue

        if only_unpaid:
            outstanding = to_number(_get(row, col.outstanding))
            # [FIX-OUTSTANDING-EPS] Toleransi Rp1 untuk pembulatan.
            if outstanding is None or outstanding <= 1.0:
                continue
        if only_no_payment:
            payment = to_number(_get(row, col.payment))
            if payment is None:
                payment = 0.0 if _get(row, col.payment) in (None, "") else None
            if payment is None or payment != 0:
                continue
        if has_payment_raw is not None:
            has_payment = _as_bool(has_payment_raw, name="has_payment")
            payment = to_number(_get(row, col.payment))
            if payment is None and _get(row, col.payment) not in (None, ""):
                continue
            row_has_payment = payment is not None and payment > 0
            if row_has_payment != has_payment:
                continue

        if min_out is not None or max_out is not None:
            n = to_number(_get(row, col.outstanding))
            if n is None or not ((min_out is None or n >= min_out) and (max_out is None or n <= max_out)):
                continue
        if min_total is not None or max_total is not None:
            n = to_number(_get(row, col.total_invoice))
            if n is None or not ((min_total is None or n >= min_total) and (max_total is None or n <= max_total)):
                continue
        if min_pay is not None or max_pay is not None:
            n = to_number(_get(row, col.payment))
            if n is None or not ((min_pay is None or n >= min_pay) and (max_pay is None or n <= max_pay)):
                continue
        if min_saldo is not None or max_saldo is not None:
            n = to_number(_get(row, col.saldo))
            if n is None or not ((min_saldo is None or n >= min_saldo) and (max_saldo is None or n <= max_saldo)):
                continue
        if min_sisa is not None or max_sisa is not None:
            sisa_key = col.sisa or col.outstanding
            n = to_number(_get(row, sisa_key))
            if n is None or not ((min_sisa is None or n >= min_sisa) and (max_sisa is None or n <= max_sisa)):
                continue
        if min_rate is not None or max_rate is not None:
            n = to_number(_get(row, col.rate))
            if n is None or not ((min_rate is None or n >= min_rate) and (max_rate is None or n <= max_rate)):
                continue
        if hari_lewat_q is not None:
            n = to_number(_get(row, col.hari_lewat))
            if n is None or n < hari_lewat_q:
                continue
        if tanpa_jatuh_tempo_q is not None and col.due:
            _want = _as_bool(tanpa_jatuh_tempo_q, name="tanpa_jatuh_tempo")
            _val = _get(row, col.due)
            _has = (_val not in (None, "")) and parse_date(_val) is not None
            if _want and _has:
                continue
            if not _want and not _has:
                continue
        if has_due_date_q is not None and col.due:
            _want = _as_bool(has_due_date_q, name="has_due_date")
            _val = _get(row, col.due)
            _has = (_val not in (None, "")) and parse_date(_val) is not None
            if _has != _want:
                continue
        if partially_paid_q is not None:
            _want = _as_bool(partially_paid_q, name="partially_paid")
            _tot = to_number(_get(row, col.total_invoice))
            _paid = to_number(_get(row, col.payment))
            _t = float(_tot) if _tot is not None else 0.0
            _p = float(_paid) if _paid is not None else 0.0
            _is_partial = (_p > 0) and (_p < _t)
            if _is_partial != _want:
                continue

        if not _row_in_period(row, period, col, sheet_day=sheet_day):
            continue

        out.append(row)

    return out

# ============================================================
# [SERVICES-REPORTS]
# ============================================================
def filter_by_shift(
    rows: Sequence[dict[str, Any]],
    shift_value: Any,
    *,
    shift_column: str | None = "shift",
    sheet_column: str | None = "_source_sheet",
) -> list[dict[str, Any]]:
    """Filter baris berdasarkan shift terkanonik `S<n>`."""
    if shift_value in (None, ""):
        return list(rows)
    raw = str(shift_value).strip().lower()
    if not raw:
        return list(rows)

    if raw.startswith("shift"):
        raw = raw[len("shift"):].strip()
    if raw.startswith("s"):
        raw = raw[1:].strip()
    if not raw.isdigit():
        return []
    target = f"S{int(raw)}"

    def _row_shift(row: dict[str, Any]) -> str | None:
        if shift_column:
            val = row.get(shift_column)
            if val not in (None, ""):
                v = str(val).strip().lower()
                if v.startswith("shift"):
                    v = v[len("shift"):].strip()
                if v.startswith("s"):
                    v = v[1:]
                if v.isdigit():
                    return f"S{int(v)}"
        if sheet_column:
            sheet_name = str(row.get(sheet_column) or "").strip()
            if sheet_name:
                m = re.search(r"\bS(\d+)\b", sheet_name, re.IGNORECASE)
                if m:
                    return f"S{int(m.group(1))}"
                parts = sheet_name.split()
                if parts and parts[-1].isdigit():
                    return f"S{int(parts[-1])}"
        return None

    return [r for r in rows if _row_shift(r) == target]

# ============================================================
# Sorting & Pagination
# ============================================================
def sort_rows(
    rows: list[dict[str, Any]],
    filters: dict[str, Any] | None,
    col: ColumnMap,
    *,
    default_sort: str = "tanggal",
) -> list[dict[str, Any]]:
    f = dict(filters or {})
    sort_by = norm(f.get("sort_by") or default_sort)
    sort_dir = norm(f.get("sort_dir") or "asc")
    reverse = sort_dir == "desc"

    def _date_key(key: str | None, row: dict[str, Any]) -> date:
        d = parse_date(_get(row, key))
        return d or date.min

    def _str_key(key: str | None, row: dict[str, Any]) -> str:
        return str(_get(row, key) or "")

    # ============================================================
    # [SERVICES-REPORTS]
    # ============================================================
    if sort_by in {"tanggal", "date"} and col.date:
        rows.sort(key=lambda r: _date_key(col.date, r), reverse=reverse)
    elif sort_by in {"jatuh_tempo", "due"} and col.due:
        rows.sort(key=lambda r: _date_key(col.due, r), reverse=reverse)
    elif sort_by in {"outstanding", "piutang", "piutang_berjalan"} and col.outstanding:
        rows.sort(key=lambda r: to_number(_get(r, col.outstanding)) or 0.0, reverse=reverse)
    elif sort_by in {"sisa", "sisa_tagihan"} and col.sisa:
        rows.sort(key=lambda r: to_number(_get(r, col.sisa)) or 0.0, reverse=reverse)
    elif sort_by in {"total", "total_invoice"} and col.total_invoice:
        rows.sort(key=lambda r: to_number(_get(r, col.total_invoice)) or 0.0, reverse=reverse)
    elif sort_by in {"saldo", "komisi"} and col.saldo:
        rows.sort(key=lambda r: to_number(_get(r, col.saldo)) or 0.0, reverse=reverse)
    elif sort_by in {"sheet", "_source_sheet"} and col.sheet:
        rows.sort(key=lambda r: _str_key(col.sheet, r), reverse=reverse)
    elif sort_by in {"selisih"} and col.selisih:
        rows.sort(
            key=lambda r: abs(to_number(_get(r, col.selisih)) or 0.0),
            reverse=reverse,
        )
    elif sort_by in {"mobil", "vehicle", "kendaraan", "nomor_mobil"} and col.vehicle:
        rows.sort(key=lambda r: _str_key(col.vehicle, r), reverse=reverse)
    elif sort_by in {"supir", "driver", "supir_kenek"} and col.driver:
        rows.sort(key=lambda r: _str_key(col.driver, r), reverse=reverse)
    elif sort_by in {"produk", "product", "nama_produk"} and col.product:
        rows.sort(key=lambda r: _str_key(col.product, r), reverse=reverse)
    elif sort_by in {"status"} and col.status:
        rows.sort(key=lambda r: _str_key(col.status, r), reverse=reverse)
    else:
        # Default berantai: date → sheet → insertion order.
        if col.date:
            rows.sort(key=lambda r: _date_key(col.date, r), reverse=reverse)
        elif col.sheet:
            rows.sort(key=lambda r: _str_key(col.sheet, r), reverse=reverse)
    return rows


@dataclass
class Page:
    rows: list[dict[str, Any]]
    page: int
    size: int
    total: int
    hidden: int


def paginate(
    rows: list[dict[str, Any]],
    filters: dict[str, Any] | None,
    *,
    default_size: int = 10,
    max_size: int = 100,
) -> Page:
    f = dict(filters or {})
    try:
        page = max(int(f.get("page") or 1), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        size = int(f.get("page_size") or default_size)
    except (TypeError, ValueError):
        size = default_size
    size = max(min(size, max_size), 1)
    total = len(rows)
    start = (page - 1) * size
    page_rows = rows[start:start + size]
    hidden = max(total - (start + len(page_rows)), 0)
    return Page(page_rows, page, size, total, hidden)


@dataclass
class QueryResult:
    period: Period
    rows: list[dict[str, Any]]
    page: Page
    filters: dict[str, Any] = field(default_factory=dict)


# ============================================================
# Combined Query Result + Audit
# ============================================================
@dataclass
class CombinedQuery:
    result: QueryResult
    combine_mode: str
    source_breakdown: dict[str, str]
    nlq: dict[str, Any]
    advanced_filter: dict[str, Any] | None
    merged_filters: dict[str, Any]


def _audit_breakdown(
    *,
    nlq_filters: dict[str, Any],
    explicit_filters: dict[str, Any],
    advanced_filter: dict[str, Any] | None,
    merged: dict[str, Any],
) -> dict[str, str]:
    out: dict[str, str] = {}
    for key in merged.keys():
        if key in explicit_filters:
            out[key] = "explicit"
        elif key in nlq_filters:
            out[key] = "nlq"
        else:
            out[key] = "default"
    if advanced_filter:
        out["*advanced*"] = "advanced"
    return out


def run_advanced_query(
    rows: Sequence[dict[str, Any]],
    *,
    natural_language_query: str | None = None,
    advanced_filter: dict[str, Any] | None = None,
    filters: dict[str, Any] | None = None,
    parameter: Any = None,
    parameter_type: Any = None,
    combine_mode: str = COMBINE_MERGE,
    col: ColumnMap | None = None,
    due_marker: bool = False,
    search_columns: Sequence[str] = (),
    default_size: int = 10,
    max_size: int = 100,
    lookahead_days: int = 30,
    sheet_day: Callable[[str], int | None] = day_from_sheet_name,
    use_claude: bool | None = None,
    claude_resolver: ClaudeQueryResolver | None = None,
) -> CombinedQuery:
    mode_norm = str(combine_mode or COMBINE_MERGE).strip().lower()
    if mode_norm not in COMBINE_MODES:
        raise ValueError(
            f"combine_mode tidak dikenal: {combine_mode!r}. "
            f"Pilih salah satu dari: {sorted(COMBINE_MODES)}"
        )

    nlq_result: dict[str, Any] = {
        "parameter": None,
        "parameter_type": None,
        "filters": {},
    }
    if natural_language_query:
        nlq_result = parse_natural_language_query(
            natural_language_query,
            use_claude=use_claude,
            claude_resolver=claude_resolver,
        )

    explicit, nested_advanced = _split_advanced_from_explicit(filters)
    if advanced_filter is None and nested_advanced is not None:
        advanced_filter = nested_advanced

    final_parameter = parameter
    final_parameter_type = parameter_type
    if final_parameter is None and final_parameter_type is None:
        final_parameter = nlq_result.get("parameter")
        final_parameter_type = nlq_result.get("parameter_type")

    nlq_filters = dict(nlq_result.get("filters") or {})
    if mode_norm == COMBINE_ADVANCED_ONLY:
        merged: dict[str, Any] = {}
    elif mode_norm == COMBINE_NLQ_ONLY:
        merged = combine_filters(
            nlq_filters=nlq_filters, explicit_filters={},
            mode=COMBINE_NLQ_ONLY,
        )
    elif mode_norm == COMBINE_EXPLICIT_ONLY:
        merged = dict(explicit)
    elif mode_norm == COMBINE_INTERSECT:
        merged = combine_filters(
            nlq_filters=nlq_filters,
            explicit_filters=explicit,
            mode=COMBINE_INTERSECT,
        )
    else:
        merged = combine_filters(
            nlq_filters=nlq_filters,
            explicit_filters=explicit,
            mode=COMBINE_MERGE,
        )

    cmap = col or ColumnMap()
    period = resolve_period(
        final_parameter, final_parameter_type, merged,
        due_marker=due_marker, lookahead_days=lookahead_days,
    )

    effective_filters: dict[str, Any] = dict(merged)
    if advanced_filter is not None:
        combined_group = build_combined_group(
            nlq_filters=nlq_filters,
            advanced_filter=advanced_filter,
            mode=mode_norm,
        )
        if combined_group is not None:
            effective_filters["advanced_filter"] = _group_to_dict(combined_group)

    filtered = filter_rows(
        list(rows),
        filters=effective_filters,
        period=period,
        col=cmap,
        search_columns=search_columns,
        sheet_day=sheet_day,
    )
    if period.kind == PERIOD_LATEST and period.limit:
        sort_rows(filtered, effective_filters, cmap, default_sort="tanggal")
        filtered = filtered[: period.limit]

    sort_rows(filtered, effective_filters, cmap, default_sort="tanggal")
    page = paginate(filtered, effective_filters, default_size=default_size, max_size=max_size)

    breakdown = _audit_breakdown(
        nlq_filters=nlq_filters,
        explicit_filters=explicit,
        advanced_filter=advanced_filter,
        merged=merged,
    )

    return CombinedQuery(
        result=QueryResult(period=period, rows=filtered, page=page, filters=effective_filters),
        combine_mode=mode_norm,
        source_breakdown=breakdown,
        nlq=nlq_result,
        advanced_filter=advanced_filter,
        merged_filters=effective_filters,
    )


def _group_to_dict(group: FilterGroup) -> dict[str, Any]:
    criteria: list[dict[str, Any]] = []
    for item in group.criteria:
        if isinstance(item, FilterGroup):
            criteria.append(_group_to_dict(item))
        elif isinstance(item, FilterCriterion):
            criteria.append({
                "field": item.field,
                "operator": item.operator,
                "value": item.value,
            })
    return {"logic": group.logic, "criteria": criteria}


# ============================================================
# Legacy entry point
# ============================================================
def run_query(
    rows: Sequence[dict[str, Any]],
    *,
    parameter: Any = None,
    parameter_type: Any = None,
    filters: dict[str, Any] | None = None,
    natural_language_query: str | None = None,
    col: ColumnMap | None = None,
    due_marker: bool = False,
    search_columns: Sequence[str] = (),
    default_size: int = 10,
    max_size: int = 100,
    lookahead_days: int = 30,
    sheet_day: Callable[[str], int | None] = day_from_sheet_name,
    use_claude: bool | None = None,
    claude_resolver: ClaudeQueryResolver | None = None,
) -> QueryResult:
    f = dict(filters or {})
    if natural_language_query is not None:
        parsed_nlq = parse_natural_language_query(
            natural_language_query,
            use_claude=use_claude,
            claude_resolver=claude_resolver,
        )
        parsed_filters = parsed_nlq["filters"]
        f = {**parsed_filters, **f}
        if parameter_type is None:
            parameter_type = parsed_nlq["parameter_type"]
            parameter = parsed_nlq["parameter"]
    cmap = col or ColumnMap()
    period = resolve_period(
        parameter, parameter_type, f,
        due_marker=due_marker,
        lookahead_days=lookahead_days,
    )
    filtered = filter_rows(
        list(rows), filters=f, period=period, col=cmap,
        search_columns=search_columns, sheet_day=sheet_day,
    )
    if period.kind == PERIOD_LATEST and period.limit:
        sort_rows(filtered, f, cmap, default_sort="tanggal")
        filtered = filtered[: period.limit]

    sort_rows(filtered, f, cmap, default_sort="tanggal")
    page = paginate(filtered, f, default_size=default_size, max_size=max_size)
    return QueryResult(period=period, rows=filtered, page=page, filters=f)


# ============================================================
# AGGREGATE HELPERS
# ============================================================

def aggregate_rows(
    rows: Sequence[dict[str, Any]],
    column: str,
    *,
    op: str = "sum",
) -> float:
    op_norm = str(op or "sum").strip().lower()
    if op_norm not in {"sum", "count", "avg", "mean", "min", "max"}:
        raise ValueError(f"op agregasi tidak dikenal: {op!r}")
    values: list[float] = []
    for row in rows:
        n = to_number(row.get(column))
        if n is not None:
            values.append(n)
    if not values:
        return 0.0
    if op_norm == "sum":
        return float(sum(values))
    if op_norm == "count":
        return float(len(values))
    if op_norm in {"avg", "mean"}:
        return float(sum(values)) / len(values)
    if op_norm == "min":
        return float(min(values))
    return float(max(values))


def group_rows(
    rows: Sequence[dict[str, Any]],
    column: str,
    *,
    transform: Callable[[Any], str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        raw = row.get(column)
        if transform is not None:
            key = transform(raw)
        else:
            text = str(raw or "").strip()
            key = text if text else "—"
        out.setdefault(key, []).append(row)
    return out


def top_n_rows(
    rows: Sequence[dict[str, Any]],
    column: str,
    n: int,
    *,
    reverse: bool = True,
) -> list[dict[str, Any]]:
    try:
        limit = max(int(n), 1)
    except (TypeError, ValueError):
        limit = 10
    ordered = sorted(
        rows,
        key=lambda r: to_number(r.get(column)) or 0.0,
        reverse=bool(reverse),
    )
    return ordered[:limit]


def find_first_row(
    rows: Sequence[dict[str, Any]],
    predicate: Callable[[dict[str, Any]], bool],
) -> dict[str, Any] | None:
    for row in rows:
        try:
            if predicate(row):
                return row
        except Exception:
            continue
    return None


__all__ = [
    "ALL_PERIODS", "PERIOD_TODAY", "PERIOD_YESTERDAY", "PERIOD_DATE",
    "PERIOD_MONTH", "PERIOD_YEAR", "PERIOD_LAST_DAYS", "PERIOD_RANGE",
    "PERIOD_LATEST", "PERIOD_NAME", "PERIOD_DUE_TODAY", "PERIOD_DUE_DATE",
    "PERIOD_DUE_DAY", "PERIOD_DUE_SOON",
    "COL_DATE", "COL_DUE", "COL_SHEET", "COL_SUB_AGENT", "COL_AGENT",
    "COL_STATUS", "COL_OUTSTANDING", "COL_TOTAL_INVOICE", "COL_PAYMENT",
    "COL_PIUTANG", "COL_SISA", "COL_SALDO", "COL_INVOICE_COUNT", "COL_NO_INV",
    "COL_COLOR", "COL_BATCH", "COL_BATCH_SEQ", "COL_BATCH_INDEX",
    "COL_SALES", "COL_NOTE", "COL_RATE", "COL_REMINDER",
    "COL_MESIN", "COL_AMBIL_KIRIM", "COL_HARI_LEWAT",
    "COL_PRODUK", "COL_MOBIL", "COL_SUPIR", "COL_SHIFT",
    "norm", "plate_norm", "to_number", "parse_date", "parse_day_range",
    "day_from_sheet_name", "month_year_from_month_spec",
    "Period", "resolve_period",
    "FilterCriterion", "FilterGroup", "parse_filter_group", "validate_filter_group",
    "SQL_FIELD_TYPES", "parse_natural_language_query", "ClaudeQueryResolver",
    "COMBINE_MERGE", "COMBINE_INTERSECT", "COMBINE_ADVANCED_ONLY",
    "COMBINE_NLQ_ONLY", "COMBINE_EXPLICIT_ONLY", "COMBINE_MODES",
    "combine_filters", "build_combined_group",
    "CombinedQuery", "run_advanced_query",
    "search_values", "search_any", "search_sheets",
    "split_multi_value", "search_values_multi", "search_any_multi",
    "filter_by_shift", "clean_name", "is_all_stopwords",
    "find_parameter", "find_filters",
    "RE_INVOICE_CUSTOM_RANGE", "parse_invoice_custom_range",
    "ColumnMap", "filter_rows", "sort_rows",
    "Page", "paginate", "QueryResult",
    "run_query", "parse_date_range", "parse_payment_one_shot",
    "aggregate_rows", "group_rows", "top_n_rows", "find_first_row",
    "RE_PIUTANG_SUMMARY", "RE_PIUTANG_COMPACT", "RE_PIUTANG_NAME",
    "RE_PAYMENT_INVOICE", "RE_PAYMENT_NAME",
    "is_payment_specific_mode", "_PAYMENT_MODE_TYPES",
    "is_piutang_summary", "is_piutang_compact",
    "is_piutang_specific_mode", "extract_piutang_name",
    "is_payment_invoice", "extract_payment_name",
    "parse_user_number",
]