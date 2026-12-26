# /home/nitesane98/Documents/Sistadim-ERP/src/services/penagihan_service.py
"""Logika bisnis laporan penagihan (domain penagihan = piutang).

Kontrak (batasan C.1):
  Service hanya menghasilkan data domain (rows, counts, sums, status,
  days_diff, `due_date`/`tanggal_date` sebagai `date` object, `period_meta`,
  `filter_context`). Presentasi WhatsApp 100% di
  `src/reports/penagihan_report.py`.

Pola mengikuti service lain di `src/services/`:
  - `__future__ import annotations`
  - Business rules di module-level (`classify_status`, `compute_sisa_tagihan`,
    `is_partially_paid`, `is_unpaid`, `compute_days_diff`) — pola
    `pendapatan_service.get_status` / `komisi_service.calculate_rate`.
  - Parse tanggal via `src.services.validation.parse_date` (pola
    `invoice_service.py`); `qf.parse_date` hanya untuk konteks filter,
    dipanggil TANPA keyword (fix `unexpected keyword argument 'iso_search'`).
  - `__all__` mengekspor class + fungsi publik.
  - Read-only service: tidak memakai `run_mutation_with_audit`
    (dipakai hanya untuk operasi write, lihat `mutation_audit.py`).
"""
from __future__ import annotations

import calendar
import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from src.services.invoice_service import InvoiceService
from src.services import query_filter as qf
from src.services.validation import parse_date as _domain_parse_date

_EPSILON = 0.001
_MIN_DATE = date(2000, 1, 1)
DEFAULT_PAGE_SIZE = 5
MAX_PAGE_SIZE = 100

_STATUS_ORDER = ("OVERDUE", "HARI INI", "AKAN DATANG", "TANPA JATUH TEMPO")

_FALLBACK_DATE_FORMATS = ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d")


# ============================================================
# Business rules — module-level (pola service codebase)
# ============================================================

def _to_date(value: Any) -> date | None:
    """Parse tanggal domain — SELALU mengembalikan `datetime.date`.

    [FIX-PENAGIHAN-DATETIME] `_domain_parse_date`
    (`src.services.validation.parse_date`) ber-signature
    ``def parse_date(v: Any) -> datetime | None`` — mengembalikan
    ``datetime``, BUKAN ``date``. Sebelumnya `_to_date` me-return
    hasilnya apa adanya, sehingga di `_enrich_row`:

        compute_days_diff(due: datetime, today: date)
            -> (today - due).days        # TypeError: date - datetime
        classify_status(due: datetime, today: date)
            -> if due < today:           # TypeError: datetime < date

    dan di `get_priority`:

        due = _to_date(...)             # datetime
        if due >= cutoff:               # TypeError: datetime >= date

    Bug ini memicu 18 FAIL di modul penagihan (S1, S2, S4, S5, S6,
    S7, S8, S9, S10, S12, S13, R1, R4, R5, R6, R7, R12, R17).

    Urutan parser (tidak berubah):
      1. `src.services.validation.parse_date` — parser domain standar.
         Normalisasi eksplisit `.date()` bila hasilnya `datetime`.
      2. `qf.parse_date(value)` — konteks filter (sudah `date`).
      3. `strptime` fallback format umum.
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    try:
        d = _domain_parse_date(value)
        if d is not None:
            # [FIX-PENAGIHAN-DATETIME] Normalisasi ke `date`.
            if isinstance(d, datetime):
                return d.date()
            if isinstance(d, date):
                return d
    except (TypeError, ValueError, AttributeError):
        pass

    try:
        d = qf.parse_date(value)
        if d is not None:
            if isinstance(d, datetime):
                return d.date()
            if isinstance(d, date):
                return d
    except (TypeError, ValueError, AttributeError):
        pass

    s = str(value).strip()
    if not s:
        return None
    for fmt in _FALLBACK_DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def classify_status(due: date | None, today: date) -> str:
    """Klasifikasi status jatuh tempo invoice.

    Sama dengan rule di `09_laporan_penagihan.txt` §13:
      - `TANPA JATUH TEMPO` bila `jatuh_tempo` kosong
      - `OVERDUE` bila `jatuh_tempo` < today
      - `HARI INI` bila `jatuh_tempo` == today
      - `AKAN DATANG` bila `jatuh_tempo` > today
    """
    if due is None:
        return "TANPA JATUH TEMPO"
    if due < today:
        return "OVERDUE"
    if due == today:
        return "HARI INI"
    return "AKAN DATANG"


def compute_days_diff(due: date | None, today: date) -> int | None:
    """Selisih hari `today - due`. Negatif bila due di masa depan."""
    if due is None:
        return None
    return (today - due).days


def compute_sisa_tagihan(total_invoice: Any, pembayaran: Any) -> float:
    """Sisa tagihan = total_invoice - pembayaran. Negatif dinormalkan ke 0."""
    return max(
        float(total_invoice or 0) - float(pembayaran or 0),
        0.0,
    )


def is_partially_paid(total_invoice: Any, pembayaran: Any) -> bool:
    """True bila 0 < pembayaran < total_invoice (sebagian sudah dibayar)."""
    p = float(pembayaran or 0)
    t = float(total_invoice or 0)
    return _EPSILON < p < t


def is_unpaid(total_invoice: Any, pembayaran: Any) -> bool:
    """True bila pembayaran = 0 dan total_invoice > 0."""
    return (
        float(pembayaran or 0) <= _EPSILON
        and float(total_invoice or 0) > _EPSILON
    )


# ============================================================
# Service
# ============================================================

class PenagihanService:
    """Business logic laporan penagihan (tanpa rendering WhatsApp)."""

    _COL = qf.ColumnMap(
        date="tanggal",
        due="jatuh_tempo",
        sheet="agen",
        agent="agen",
        sub_agent="sub_agen",
        customer="nama_customer",
        outstanding="outstanding",
        sisa=None,
        total_invoice="total_invoice",
        payment="pembayaran",
        no_inv="no_inv",
    )
    _SEARCH_COLUMNS = ("agen", "sub_agen", "nama_customer", "no_inv")

    def __init__(self, service: InvoiceService | None = None):
        self.service = service or InvoiceService()

    # ------------------------------------------------------------------
    # DATA FETCH
    # ------------------------------------------------------------------
    def _all_rows(self, today: date | None = None) -> list[dict[str, Any]]:
        today = today or date.today()
        out: list[dict[str, Any]] = []
        for sheet in self.service.list_sheets():
            try:
                out.extend(self.service.business_rows(sheet, today=today))
            except Exception:
                continue
        return out

    def _outstanding_rows(self, today: date) -> list[dict[str, Any]]:
        return [
            r for r in self._all_rows(today)
            if float(r.get("outstanding") or 0) > _EPSILON
        ]

    # ------------------------------------------------------------------
    # ENRICHMENT (pakai business rules module-level)
    # ------------------------------------------------------------------
    @classmethod
    def _enrich_row(cls, row: dict[str, Any], today: date) -> dict[str, Any]:
        due = _to_date(row.get("jatuh_tempo"))
        tgl = _to_date(row.get("tanggal"))
        out = dict(row)
        out["due_date"] = due
        out["tanggal_date"] = tgl
        out["days_diff"] = compute_days_diff(due, today)
        out["status"] = classify_status(due, today)
        return out

    @classmethod
    def _enrich_rows(
        cls, rows: list[dict[str, Any]], today: date,
    ) -> list[dict[str, Any]]:
        return [cls._enrich_row(r, today) for r in rows]

    @staticmethod
    def _unique_agens(rows: list[dict[str, Any]]) -> set[str]:
        return {
            str(r.get("agen") or "").strip()
            for r in rows
            if str(r.get("agen") or "").strip()
        }

    @staticmethod
    def _sum_outstanding(rows: list[dict[str, Any]]) -> float:
        return sum(float(r.get("outstanding") or 0) for r in rows)

    # ------------------------------------------------------------------
    # PERIODE
    # ------------------------------------------------------------------
    @classmethod
    def resolve_period(
        cls, parameter, parameter_type,
    ) -> tuple[qf.Period, dict[str, Any]]:
        ptype = str(parameter_type or "").strip().lower()
        today = date.today()

        if ptype == "":
            return qf.Period(None, None, "", ""), {"mode": "all"}

        if ptype in ("today", "due_today"):
            return (
                qf.Period(today, today, "", qf.PERIOD_DUE_DATE),
                {"mode": "date", "start": today, "end": today},
            )

        if ptype == "yesterday":
            d = today - timedelta(days=1)
            return (
                qf.Period(d, d, "", qf.PERIOD_DUE_DATE),
                {"mode": "date", "start": d, "end": d},
            )

        if ptype == "date":
            d = _to_date(parameter)
            if d is None:
                return (
                    qf.Period(None, None, "", qf.PERIOD_DUE_DATE),
                    {"mode": "date", "start": None, "end": None},
                )
            return (
                qf.Period(d, d, "", qf.PERIOD_DUE_DATE),
                {"mode": "date", "start": d, "end": d},
            )

        if ptype == "range":
            parsed = qf.parse_day_range(parameter)
            if parsed:
                sd, ed, ms = parsed
                if ms:
                    parsed_my = qf.month_year_from_month_spec(ms)
                    if parsed_my:
                        yyyy, mm = parsed_my
                        last_day = calendar.monthrange(yyyy, mm)[1]
                        if ed is None:
                            ed = last_day
                        ed = min(int(ed), last_day)
                        sd = max(int(sd), 1)
                        start = date(yyyy, mm, sd)
                        end = date(yyyy, mm, ed)
                        return (
                            qf.Period(start, end, "", qf.PERIOD_DUE_DATE),
                            {"mode": "range", "start": start, "end": end},
                        )
            dr = qf.parse_date_range(parameter)
            if dr:
                s, e = dr
                return (
                    qf.Period(s, e, "", qf.PERIOD_DUE_DATE),
                    {"mode": "range", "start": s, "end": e},
                )
            return (
                qf.Period(None, None, "", qf.PERIOD_DUE_DATE),
                {"mode": "range", "start": None, "end": None},
            )

        if ptype == "month":
            spec = str(parameter or "").strip()
            parsed_my = qf.month_year_from_month_spec(spec)
            if parsed_my:
                yyyy, mm = parsed_my
                start = date(yyyy, mm, 1)
                end = date(yyyy, mm, calendar.monthrange(yyyy, mm)[1])
                return (
                    qf.Period(start, end, "", qf.PERIOD_DUE_DATE),
                    {"mode": "month", "start": start, "end": end},
                )
            start = today.replace(day=1)
            end = date(today.year, today.month,
                       calendar.monthrange(today.year, today.month)[1])
            return (
                qf.Period(start, end, "", qf.PERIOD_DUE_DATE),
                {"mode": "month", "start": start, "end": end},
            )

        if ptype == "last_days":
            try:
                n = max(int(parameter), 1)
            except (TypeError, ValueError):
                n = 30
            end = today
            start = end - timedelta(days=n - 1)
            return (
                qf.Period(start, end, "", qf.PERIOD_DUE_DATE),
                {"mode": "relative_days", "start": start, "end": end, "days": n},
            )

        return qf.Period(None, None, "", ""), {"mode": "all"}

    # ------------------------------------------------------------------
    # FILTER / SORT
    # ------------------------------------------------------------------
    @classmethod
    def _apply_filters(cls, rows, filters, period):
        return qf.filter_rows(
            rows,
            filters=filters or {},
            period=period,
            col=cls._COL,
            search_columns=cls._SEARCH_COLUMNS,
        )

    @staticmethod
    def _normalize_sort_filter(filters: dict[str, Any]) -> dict[str, Any]:
        out = dict(filters or {})
        if str(out.get("sort_by") or "").strip().lower() in {"sisa", "sisa_tagihan"}:
            out["sort_by"] = "outstanding"
        return out

    @classmethod
    def _sort_rows(cls, rows, filters):
        return qf.sort_rows(
            rows, cls._normalize_sort_filter(filters), cls._COL,
            default_sort="jatuh_tempo",
        )

    # ------------------------------------------------------------------
    # FILTER CONTEXT
    # ------------------------------------------------------------------
    @classmethod
    def _filter_context(
        cls, filters: dict[str, Any], parameter, parameter_type,
        rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        ctx: dict[str, Any] = {}

        def _resolve(q_raw: str) -> str:
            up = str(q_raw).strip().upper()
            agen_set = {str(r.get("agen") or "").strip().upper() for r in rows}
            cust_set = {str(r.get("nama_customer") or "").strip().upper() for r in rows}
            sub_set = {str(r.get("sub_agen") or "").strip().upper() for r in rows}
            if up and up in agen_set:
                return "agen"
            if up and (up in cust_set or up in sub_set):
                return "customer"
            return "search"

        q = filters.get("q")
        if q:
            ctx["q"] = {"raw": str(q).strip().upper(), "resolved_as": _resolve(q)}

        if parameter_type == "name" and parameter:
            ctx["name"] = {
                "raw": str(parameter).strip().upper(),
                "resolved_as": _resolve(parameter),
            }

        name = (
            filters.get("nama_customer")
            or filters.get("customer")
            or filters.get("agen")
            or filters.get("sheet")
        )
        if name and not (parameter_type == "name" and parameter):
            ctx["customer"] = str(name).upper()

        sub = filters.get("sub_agent") or filters.get("sub_agen")
        if sub:
            sub_up = str(sub).upper()
            if ctx.get("customer") != sub_up:
                ctx["customer"] = sub_up

        sort_by = str(filters.get("sort_by") or "").strip().lower()
        if sort_by in {"sisa", "sisa_tagihan", "outstanding"}:
            ctx["sort_by"] = "outstanding"
        elif sort_by in {"jatuh_tempo", "due"}:
            ctx["sort_by"] = "jatuh_tempo"

        sort_dir = str(filters.get("sort_dir") or "").strip().lower()
        if sort_dir:
            ctx["sort_dir"] = sort_dir

        min_val = filters.get("min_sisa_piutang") or filters.get("min_piutang")
        if min_val:
            try:
                ctx["min_value"] = float(min_val)
            except (TypeError, ValueError):
                pass

        return ctx

    # ------------------------------------------------------------------
    # PAYLOAD BUILDER
    # ------------------------------------------------------------------
    @classmethod
    def _build_list_payload(
        cls,
        rows: list[dict[str, Any]],
        today: date,
        *,
        period_meta: dict[str, Any],
        filter_context: dict[str, Any],
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, Any]:
        enriched = cls._enrich_rows(rows, today)
        total_count = len(enriched)
        total_sisa = cls._sum_outstanding(enriched)
        total_agens = len(cls._unique_agens(enriched))

        start = max((page - 1) * page_size, 0)
        end = start + page_size
        shown_raw = enriched[start:end]
        shown_agens = len(cls._unique_agens(shown_raw))

        return {
            "all_rows": enriched,
            "shown_rows": shown_raw,
            "total_count": total_count,
            "total_sisa": total_sisa,
            "total_agens": total_agens,
            "shown_agens": shown_agens,
            "hidden": max(total_count - end, 0),
            "page": page,
            "page_size": page_size,
            "period": period_meta,
            "filter_context": filter_context,
        }

    # ==================================================================
    # OUTSTANDING (parameterized)
    # ==================================================================
    def get_outstanding(
        self,
        parameter: Any = None,
        parameter_type: Any = None,
        *,
        filters: dict[str, Any] | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, Any]:
        f = dict(filters or {})
        today = date.today()
        rows = self._outstanding_rows(today)

        if parameter_type == "name" and parameter:
            target = str(parameter).strip().lower()
            rows = [
                r for r in rows
                if target in str(r.get("agen") or "").lower()
                or target in str(r.get("nama_customer") or "").lower()
                or target in str(r.get("sub_agen") or "").lower()
            ]
            filter_period = qf.Period(None, None, "", "")
            period_meta = {"mode": "all"}
        else:
            filter_period, period_meta = self.resolve_period(
                parameter, parameter_type,
            )

        rows = self._apply_filters(rows, f, filter_period)
        rows = self._sort_rows(rows, f)
        ctx = self._filter_context(f, parameter, parameter_type, rows)

        return self._build_list_payload(
            rows, today,
            period_meta=period_meta, filter_context=ctx,
            page=page, page_size=page_size,
        )

    def get_overdue(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        period = qf.Period(
            _MIN_DATE, today - timedelta(days=1),
            "", qf.PERIOD_DUE_DATE,
        )
        rows = self._apply_filters(rows, {}, period)
        rows = self._sort_rows(rows, {})
        return self._build_list_payload(
            rows, today,
            period_meta={"mode": "snapshot", "start": today, "end": today},
            filter_context={},
        )

    def get_due_today(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        period = qf.Period(today, today, "", qf.PERIOD_DUE_DATE)
        rows = self._apply_filters(rows, {}, period)
        rows = self._sort_rows(rows, {})
        return self._build_list_payload(
            rows, today,
            period_meta={"mode": "date", "start": today, "end": today},
            filter_context={},
        )

    def get_due_soon(self, days: int = 7) -> dict[str, Any]:
        today = date.today()
        try:
            n = max(int(days), 1)
        except (TypeError, ValueError):
            n = 7
        rows = self._outstanding_rows(today)
        period = qf.Period(
            today + timedelta(days=1),
            today + timedelta(days=n),
            "", qf.PERIOD_DUE_DATE,
        )
        rows = self._apply_filters(rows, {}, period)
        rows = self._sort_rows(rows, {})
        return self._build_list_payload(
            rows, today,
            period_meta={
                "mode": "relative_days",
                "start": today + timedelta(days=1),
                "end": today + timedelta(days=n), "days": n,
            },
            filter_context={},
        )

    def get_this_month(self, parameter: str | None = None) -> dict[str, Any]:
        today = date.today()
        spec = str(parameter or "").strip() or today.strftime("%m-%Y")
        filter_period, meta = self.resolve_period(spec, "month")
        rows = self._outstanding_rows(today)
        rows = self._apply_filters(rows, {}, filter_period)
        rows = self._sort_rows(rows, {})
        return self._build_list_payload(
            rows, today, period_meta=meta, filter_context={},
        )

    def get_detail_invoice(self, no_inv: str) -> dict[str, Any] | None:
        target = str(no_inv or "").strip().upper()
        if not target:
            return None
        today = date.today()
        for row in self._outstanding_rows(today):
            if str(row.get("no_inv") or "").strip().upper() == target:
                enriched = self._enrich_row(row, today)
                enriched["batch_seq"] = int(enriched.get("batch_index") or 0)
                enriched["kuantitas"] = (
                    float(enriched.get("kristal") or 0)
                    + float(enriched.get("serut") or 0)
                )
                return enriched
        return None

    # ==================================================================
    # REMINDER / RECAP / EXPORT PAYLOAD
    # ==================================================================
    def get_reminder_payload(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        period = qf.Period(
            _MIN_DATE, today - timedelta(days=1), "", qf.PERIOD_DUE_DATE,
        )
        overdue = self._apply_filters(rows, {}, period)
        overdue = self._sort_rows(overdue, {})
        enriched = self._enrich_rows(overdue, today)

        recipient = ""
        error: str | None = None
        try:
            from src.config.settings import settings
            recipient = str(
                getattr(settings, "finance_admin_phone", "") or ""
            ).strip()
        except Exception as exc:
            error = f"Gagal memuat settings: {exc}"
        if not error and not recipient:
            error = "`FINANCE_ADMIN_PHONE` belum dikonfigurasi."

        items = [
            {
                "no_inv": r.get("no_inv") or "-",
                "outstanding": float(r.get("outstanding") or 0),
                "status": r["status"],
                "days_diff": r["days_diff"],
                "due_date": r["due_date"],
            }
            for r in enriched
        ]
        return {
            "today": today,
            "has_overdue": len(items) > 0,
            "count": len(items),
            "total": self._sum_outstanding(enriched),
            "items": items[:20],
            "hidden": max(len(items) - 20, 0),
            "recipient": recipient,
            "error": error,
        }

    _EXPORT_FIELDS: tuple[str, ...] = (
        "no_inv", "tanggal", "agen", "nama_customer", "jatuh_tempo",
        "total_invoice", "pembayaran", "outstanding", "status",
    )
    
    def get_due_today_payload(self) -> dict[str, Any]:
        """[FIX-AUTOREMINDER] Payload reminder untuk tagihan JATUH TEMPO
        HARI INI (due == today), bukan overdue. Dipakai scheduler harian.
        """
        today = date.today()
        rows = self._outstanding_rows(today)
        period = qf.Period(today, today, "", qf.PERIOD_DUE_DATE)
        due_today = self._apply_filters(rows, {}, period)
        due_today = self._sort_rows(due_today, {})
        enriched = self._enrich_rows(due_today, today)

        recipient = ""
        error: str | None = None
        try:
            from src.config.settings import settings
            recipient = str(
                getattr(settings, "finance_admin_phone", "") or ""
            ).strip()
        except Exception as exc:  # noqa: BLE001
            error = f"Gagal memuat settings: {exc}"
        if not error and not recipient:
            error = "`FINANCE_ADMIN_PHONE` belum dikonfigurasi."

        items = [
            {
                "agen": r.get("agen") or "-",
                "no_inv": r.get("no_inv") or "-",
                "outstanding": float(r.get("outstanding") or 0),
            }
            for r in enriched
        ]
        return {
            "today": today,
            "has_data": len(items) > 0,
            "count": len(items),
            "total": self._sum_outstanding(enriched),
            "items": items[:20],
            "hidden": max(len(items) - 20, 0),
            "recipient": recipient,
            "error": error,
        }

    def get_export_info(self, fmt: str) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        return {"count": len(rows), "fmt": fmt}

    def get_export_rows(self) -> list[dict[str, Any]]:
        today = date.today()
        rows = self._outstanding_rows(today)
        rows = self._sort_rows(rows, {})
        return self._enrich_rows(rows, today)

    def export_csv(self, delimiter: str = ",") -> str:
        rows = self.get_export_rows()
        buf = io.StringIO()
        writer = csv.DictWriter(
            buf, fieldnames=list(self._EXPORT_FIELDS),
            delimiter=delimiter, quoting=csv.QUOTE_MINIMAL,
            lineterminator="\n",
        )
        writer.writeheader()
        for r in rows:
            out: dict[str, Any] = {}
            for k in self._EXPORT_FIELDS:
                v = r.get(k)
                if k in ("tanggal", "jatuh_tempo"):
                    d = _to_date(v)
                    out[k] = d.strftime("%d-%m-%Y") if d else ""
                else:
                    out[k] = v if v not in (None, "") else ""
            writer.writerow(out)
        return buf.getvalue()

    def export_excel(self) -> bytes:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        rows = self.get_export_rows()
        wb = Workbook()
        ws = wb.active
        ws.title = "Penagihan"

        headers = [
            "No. Invoice", "Tanggal", "Agen", "Customer",
            "Jatuh Tempo", "Total Invoice", "Pembayaran",
            "Sisa Tagihan", "Status",
        ]
        header_fill = PatternFill(
            start_color="1F4E79", end_color="1F4E79", fill_type="solid",
        )
        header_font = Font(bold=True, color="FFFFFF")
        for i, h in enumerate(headers, 1):
            c = ws.cell(row=1, column=i, value=h)
            c.fill = header_fill
            c.font = header_font

        for row_idx, r in enumerate(rows, 2):
            tgl = _to_date(r.get("tanggal"))
            due = _to_date(r.get("jatuh_tempo"))
            ws.cell(row=row_idx, column=1, value=r.get("no_inv") or "")
            ws.cell(row=row_idx, column=2,
                    value=tgl.strftime("%d-%m-%Y") if tgl else "")
            ws.cell(row=row_idx, column=3, value=r.get("agen") or "")
            ws.cell(row=row_idx, column=4,
                    value=r.get("nama_customer") or r.get("sub_agen") or "")
            ws.cell(row=row_idx, column=5,
                    value=due.strftime("%d-%m-%Y") if due else "")
            ws.cell(row=row_idx, column=6,
                    value=float(r.get("total_invoice") or 0))
            ws.cell(row=row_idx, column=7,
                    value=float(r.get("pembayaran") or 0))
            ws.cell(row=row_idx, column=8,
                    value=float(r.get("outstanding") or 0))
            ws.cell(row=row_idx, column=9, value=r.get("status") or "")

        ws.column_dimensions["A"].width = 22
        ws.column_dimensions["B"].width = 14
        ws.column_dimensions["C"].width = 18
        ws.column_dimensions["D"].width = 22
        ws.column_dimensions["E"].width = 14
        for col in ("F", "G", "H"):
            ws.column_dimensions[col].width = 16
        ws.column_dimensions["I"].width = 14

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    # ==================================================================
    # R1 — RINGKASAN
    # ==================================================================
    def get_summary(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        if not rows:
            return {"today": today, "total_count": 0}
        enriched = self._enrich_rows(rows, today)
        by_status: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"count": 0, "total": 0.0},
        )
        for r in enriched:
            by_status[r["status"]]["count"] += 1
            by_status[r["status"]]["total"] += float(r.get("outstanding") or 0)

        status_items = [
            {
                "status": s,
                "count": by_status[s]["count"],
                "total": by_status[s]["total"],
            }
            for s in _STATUS_ORDER if s in by_status
        ]

        groups = qf.group_rows(rows, "agen")
        ranking: list[dict[str, Any]] = []
        for agen, group in groups.items():
            total = sum(float(x.get("outstanding") or 0) for x in group)
            if total > 0:
                ranking.append({"agen": agen, "total": total, "count": len(group)})
        ranking.sort(key=lambda x: -x["total"])

        return {
            "today": today,
            "total_count": len(enriched),
            "total_nilai": sum(float(r.get("total_invoice") or 0) for r in enriched),
            "total_pembayaran": sum(float(r.get("pembayaran") or 0) for r in enriched),
            "total_sisa": self._sum_outstanding(enriched),
            "by_status": status_items,
            "top3": ranking[:3],
        }

    def get_by_agent(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        groups = qf.group_rows(rows, "agen")
        items: list[dict[str, Any]] = []
        for agen, group in groups.items():
            total = sum(float(r.get("outstanding") or 0) for r in group)
            if total > 0:
                items.append({"agen": agen, "total": total, "count": len(group)})
        items.sort(key=lambda x: -x["total"])
        return {
            "today": today,
            "items": items,
            "total": sum(i["total"] for i in items),
        }

    def get_by_customer(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)

        def _cust_key(r):
            return str(
                r.get("nama_customer") or r.get("sub_agen") or ""
            ).strip()

        groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            groups[(str(r.get("agen") or ""), _cust_key(r))].append(r)

        items: list[dict[str, Any]] = []
        for (agen, customer), group in groups.items():
            total = sum(float(r.get("outstanding") or 0) for r in group)
            if total > 0:
                items.append({
                    "agen": agen, "customer": customer,
                    "total": total, "count": len(group),
                })
        items.sort(key=lambda x: -x["total"])
        return {
            "today": today,
            "items": items,
            "total": sum(i["total"] for i in items),
        }

    def get_totals(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        enriched = self._enrich_rows(rows, today)
        return {
            "today": today,
            "total_count": len(enriched),
            "total_nilai": sum(float(r.get("total_invoice") or 0) for r in enriched),
            "total_pembayaran": sum(float(r.get("pembayaran") or 0) for r in enriched),
            "total_sisa": self._sum_outstanding(enriched),
        }

    def get_priority(
        self, min_days: int = 7, min_sisa: float = 500_000,
    ) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        cutoff = today - timedelta(days=max(int(min_days), 1))
        items: list[dict[str, Any]] = []
        for r in rows:
            due = _to_date(r.get("jatuh_tempo"))
            if due is None or due >= cutoff:
                continue
            s = float(r.get("outstanding") or 0)
            if s < float(min_sisa):
                continue
            items.append({
                "agen": r.get("agen") or "-",
                "outstanding": s,
                "no_inv": r.get("no_inv") or "-",
                "days_overdue": (today - due).days,
            })
        items.sort(key=lambda x: -x["outstanding"])
        return {
            "today": today,
            "items": items,
            "total": sum(i["outstanding"] for i in items),
            "count": len(items),
        }

    def get_top_tagihan(self, limit: int = 5) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        try:
            n = max(int(limit), 1)
        except (TypeError, ValueError):
            n = 5
        top = qf.top_n_rows(rows, "outstanding", n, reverse=True)
        enriched = self._enrich_rows(top, today)
        items = [
            {
                "agen": r.get("agen") or "-",
                "outstanding": float(r.get("outstanding") or 0),
                "no_inv": r.get("no_inv") or "-",
                "status": r["status"],
                "days_diff": r["days_diff"],
            }
            for r in enriched
        ]
        return {
            "today": today,
            "items": items,
            "total": sum(i["outstanding"] for i in items),
            "count": len(items),
        }

    def get_due_this_week(self) -> dict[str, Any]:
        today = date.today()
        start = today
        end = start + timedelta(days=6)
        rows = self._outstanding_rows(today)
        period = qf.Period(start, end, "", qf.PERIOD_DUE_DATE)
        rows = self._apply_filters(rows, {}, period)
        rows = self._sort_rows(rows, {})
        enriched = self._enrich_rows(rows, today)
        return {
            "today": today,
            "start": start,
            "end": end,
            "rows": enriched,
            "total_count": len(enriched),
            "total_sisa": self._sum_outstanding(enriched),
        }

    def get_no_due_date(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        filtered = [
            r for r in rows
            if _to_date(r.get("jatuh_tempo")) is None
        ]
        items = [
            {
                "agen": r.get("agen") or "-",
                "no_inv": r.get("no_inv") or "-",
                "outstanding": float(r.get("outstanding") or 0),
            }
            for r in filtered
        ]
        return {
            "today": today,
            "items": items,
            "total": sum(i["outstanding"] for i in items),
            "count": len(items),
        }

    def get_with_note(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        filtered = [
            r for r in rows
            if str(r.get("catatan") or "").strip()
            and str(r.get("catatan") or "").strip() not in {"-", "–"}
        ]
        items = [
            {
                "agen": r.get("agen") or "-",
                "no_inv": r.get("no_inv") or "-",
                "outstanding": float(r.get("outstanding") or 0),
                "catatan": str(r.get("catatan")).strip(),
            }
            for r in filtered
        ]
        return {"today": today, "items": items, "count": len(items)}

    def _reminder_supported(self, rows: list[dict[str, Any]]) -> bool:
        return any("reminder_terkirim" in r for r in rows)

    def get_reminded(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        if not self._reminder_supported(rows):
            return {"supported": False}
        filtered = [r for r in rows if r.get("reminder_terkirim")]
        return {
            "supported": True,
            "today": today,
            "rows": filtered,
            "total_count": len(filtered),
            "total_sisa": sum(float(r.get("outstanding") or 0) for r in filtered),
        }

    def get_not_reminded(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        if not self._reminder_supported(rows):
            return {"supported": False}
        filtered = [r for r in rows if not r.get("reminder_terkirim")]
        return {
            "supported": True,
            "today": today,
            "rows": filtered,
            "total_count": len(filtered),
            "total_sisa": sum(float(r.get("outstanding") or 0) for r in filtered),
        }

    def get_by_batch(self, batch_index: int) -> dict[str, Any]:
        today = date.today()
        try:
            idx = int(batch_index)
        except (TypeError, ValueError):
            return {"error": "invalid", "batch_index": None}
        rows = self._outstanding_rows(today)
        filtered = [r for r in rows if int(r.get("batch_index") or 0) == idx]
        filtered = self._sort_rows(filtered, {})
        enriched = self._enrich_rows(filtered, today)
        items = [
            {
                "agen": r.get("agen") or "-",
                "no_inv": r.get("no_inv") or "-",
                "outstanding": float(r.get("outstanding") or 0),
                "tanggal_date": r["tanggal_date"],
                "status": r["status"],
            }
            for r in enriched
        ]
        return {
            "error": None,
            "today": today,
            "batch_index": idx,
            "items": items,
            "total_count": len(items),
            "total_sisa": self._sum_outstanding(enriched),
        }

    def get_by_color(self, color: str) -> dict[str, Any]:
        return {"supported": False, "color": color}

    def get_partially_paid(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        filtered = [
            r for r in rows
            if is_partially_paid(r.get("total_invoice"), r.get("pembayaran"))
        ]
        items = [
            {
                "agen": r.get("agen") or "-",
                "no_inv": r.get("no_inv") or "-",
                "outstanding": float(r.get("outstanding") or 0),
                "total_invoice": float(r.get("total_invoice") or 0),
                "pembayaran": float(r.get("pembayaran") or 0),
            }
            for r in filtered
        ]
        return {
            "today": today,
            "items": items,
            "total": sum(i["outstanding"] for i in items),
            "count": len(items),
        }

    def get_unpaid_no_payment(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        filtered = [
            r for r in rows
            if is_unpaid(r.get("total_invoice"), r.get("pembayaran"))
        ]
        items = [
            {
                "agen": r.get("agen") or "-",
                "no_inv": r.get("no_inv") or "-",
                "outstanding": float(r.get("outstanding") or 0),
            }
            for r in filtered
        ]
        return {
            "today": today,
            "items": items,
            "total": sum(i["outstanding"] for i in items),
            "count": len(items),
        }

    def get_compare_periods(self) -> dict[str, Any]:
        today = date.today()
        this_month_spec = today.strftime("%m-%Y")
        if today.month == 1:
            prev = date(today.year - 1, 12, 1)
        else:
            prev = date(today.year, today.month - 1, 1)
        last_month_spec = prev.strftime("%m-%Y")

        this_period, this_meta = self.resolve_period(this_month_spec, "month")
        last_period, last_meta = self.resolve_period(last_month_spec, "month")
        rows = self._outstanding_rows(today)
        this_rows = self._apply_filters(rows, {}, this_period)
        last_rows = self._apply_filters(rows, {}, last_period)

        this_n = len(this_rows)
        last_n = len(last_rows)
        this_val = sum(float(r.get("outstanding") or 0) for r in this_rows)
        last_val = sum(float(r.get("outstanding") or 0) for r in last_rows)
        diff_n = this_n - last_n
        diff_val = this_val - last_val
        pct_n = (diff_n / last_n * 100.0) if last_n else 0.0
        pct_val = (diff_val / last_val * 100.0) if last_val else 0.0

        if diff_val > 0:
            trend = "NAIK"
        elif diff_val < 0:
            trend = "TURUN"
        else:
            trend = "STABIL"

        return {
            "today": today,
            "this_meta": this_meta,
            "last_meta": last_meta,
            "this_count": this_n,
            "this_val": this_val,
            "last_count": last_n,
            "last_val": last_val,
            "diff_count": diff_n,
            "diff_val": diff_val,
            "pct_count": pct_n,
            "pct_val": pct_val,
            "trend": trend,
        }

    def get_paid_invoices(self) -> dict[str, Any]:
        today = date.today()
        all_rows = self._all_rows(today)
        paid = [
            r for r in all_rows
            if float(r.get("outstanding") or 0) <= _EPSILON
            and float(r.get("total_invoice") or 0) > _EPSILON
        ]
        paid.sort(
            key=lambda r: _to_date(r.get("tanggal")) or date.min,
            reverse=True,
        )
        enriched = self._enrich_rows(paid, today)
        items = [
            {
                "no_inv": r.get("no_inv") or "-",
                "total_invoice": float(r.get("total_invoice") or 0),
                "tanggal_date": r["tanggal_date"],
            }
            for r in enriched
        ]
        return {
            "today": today,
            "items": items[:10],
            "hidden": max(len(items) - 10, 0),
            "total": sum(i["total_invoice"] for i in items),
            "count": len(items),
        }

    def get_validate_sisa(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        items: list[dict[str, Any]] = []
        for r in rows:
            total = float(r.get("total_invoice") or 0)
            byr = float(r.get("pembayaran") or 0)
            sisa = float(r.get("outstanding") or 0)
            normal_sisa = compute_sisa_tagihan(total, byr)
            items.append({
                "agen": r.get("agen") or "-",
                "no_inv": r.get("no_inv") or "-",
                "total": total,
                "pembayaran": byr,
                "sisa": sisa,
                "is_ok": abs(sisa - normal_sisa) <= _EPSILON,
            })
        return {
            "today": today,
            "items": items[:20],
            "hidden": max(len(items) - 20, 0),
            "count": len(items),
        }

    def get_recap_payload(self) -> dict[str, Any]:
        today = date.today()
        rows = self._outstanding_rows(today)
        recipient = ""
        error: str | None = None
        try:
            from src.config.settings import settings
            recipient = str(
                getattr(settings, "finance_admin_phone", "") or ""
            ).strip()
        except Exception as exc:
            error = f"Gagal memuat settings: {exc}"
        if not error and not recipient:
            error = "`FINANCE_ADMIN_PHONE` belum dikonfigurasi."
        return {
            "today": today,
            "has_data": len(rows) > 0,
            "count": len(rows),
            "total": self._sum_outstanding(rows),
            "recipient": recipient,
            "error": error,
        }


__all__ = [
    "PenagihanService",
    "classify_status", "compute_days_diff", "compute_sisa_tagihan",
    "is_partially_paid", "is_unpaid",
]