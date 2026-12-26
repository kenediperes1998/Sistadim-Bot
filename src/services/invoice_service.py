"""Invoice Gate + business rules siklus & penerbitan invoice.

[REFACTOR-OPSI-B] Perubahan v3:
  - business_rows() TIDAK lagi melakukan re-chunking / FIFO settlement.
    Batching = chunking count-based di derivasi.py (dieksekusi DeriveWorker).
    FIFO settlement = materialized di batch_summary oleh DeriveWorker.
  - _build_cycle_row() & _build_transaction_row() DIHAPUS. Diganti
    _to_batch_row() & _to_transaction_row() yang HANYA membaca field __*
    dari adapter (adapter memproyeksikan v_ledger_b).
  - _row_due_date() DIHAPUS (tidak dipakai lagi).
  - Override source_marks_lunas DIHAPUS. LUNAS ditentukan 100% oleh
    outstanding dari FIFO settlement.

[FIX-A3-JATUH-TEMPO] JATUH TEMPO tetap diambil dari view (computed A.4
= tanggal_mulai + termin_hari). CATATAN JATUH TEMPO (tanggal terbit
invoice) tetap sebagai field terpisah.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Callable
from sqlalchemy import text

from src.services.validation import is_date, parse_date, to_num

# ============================================================
# Business rules — siklus & penerbitan invoice (legacy utility)
# ============================================================
DEFAULT_CYCLE = 30
MIN_CYCLE = 3
MAX_CYCLE = 90
_INVOICE_TEXT = "TERBITKAN INVOICE"
_TRUE_FLAGS = {"1", "TRUE", "YES", "YA", "Y"}
_FALSE_FLAGS = {"0", "FALSE", "NO", "TIDAK", "N"}
_AMOUNT_EPSILON = 0.001


def detect_cycle_from_h(
    rows: list[dict[str, Any]],
    col_catatan_jt: str | None,
    col_tanggal: str | None,
    col_invoice_trigger: str | None = None,
    *,
    min_cycle: int = MIN_CYCLE,
    max_cycle: int = MAX_CYCLE,
    fallback: int = DEFAULT_CYCLE,
    prefer_mode: bool = False,
    get_value: Callable[[dict, str | None], Any] | None = None,
) -> tuple[int, str, dict[str, int]]:
    getter = get_value or (lambda row, col: row.get(col) if col else None)
    detail: dict[str, int] = {}

    def _pick(values: list[int]) -> int | None:
        if not values:
            return None
        if prefer_mode:
            from collections import Counter
            return int(Counter(values).most_common(1)[0][0])
        values_sorted = sorted(values)
        n = len(values_sorted)
        median = (
            (values_sorted[n // 2 - 1] + values_sorted[n // 2]) / 2
            if n % 2 == 0
            else values_sorted[n // 2]
        )
        return int(round(median))

    h_dates: list[datetime] = []
    for row in rows:
        h = getter(row, col_catatan_jt)
        if h is None or not is_date(h):
            continue
        d = parse_date(h)
        if d is not None:
            h_dates.append(d)
    detail["n_h_dates"] = len(h_dates)

    if len(h_dates) >= 2:
        h_sorted = sorted(h_dates)
        gaps = [(h_sorted[i + 1] - h_sorted[i]).days
                for i in range(len(h_sorted) - 1)]
        valid = [g for g in gaps if min_cycle <= g <= max_cycle]
        detail["n_h_gaps"] = len(valid)
        picked = _pick(valid)
        if picked is not None:
            return picked, "H-gap", detail

    if col_tanggal:
        diffs: list[int] = []
        for row in rows:
            h = getter(row, col_catatan_jt)
            a = getter(row, col_tanggal)
            if h is None or a is None:
                continue
            if not is_date(h) or not is_date(a):
                continue
            dh = parse_date(h)
            da = parse_date(a)
            if dh is None or da is None:
                continue
            diff = (dh - da).days
            if min_cycle <= diff <= max_cycle:
                diffs.append(diff)
        detail["n_h_minus_a"] = len(diffs)
        picked = _pick(diffs)
        if picked is not None:
            return picked, "H-minus-A", detail

    if col_invoice_trigger and col_tanggal:
        inv_dates: list[datetime] = []
        for row in rows:
            g = getter(row, col_invoice_trigger)
            a = getter(row, col_tanggal)
            if g is None or a is None:
                continue
            g_up = str(g).upper()
            if "LUNAS" not in g_up and _INVOICE_TEXT not in g_up:
                continue
            d = parse_date(a)
            if d is not None:
                inv_dates.append(d)
        detail["n_g_lunas"] = len(inv_dates)
        if len(inv_dates) >= 2:
            inv_sorted = sorted(inv_dates)
            gaps = [(inv_sorted[i + 1] - inv_sorted[i]).days
                    for i in range(len(inv_sorted) - 1)]
            valid = [g for g in gaps if min_cycle <= g <= max_cycle]
            detail["n_g_gaps"] = len(valid)
            picked = _pick(valid)
            if picked is not None:
                return picked, "G-LUNAS-gap", detail

    return fallback, "fallback", detail


def has_invoice_text(g_value: Any) -> bool:
    return _INVOICE_TEXT in str(g_value or "").upper()


def cycle_hit(counter: int, cycle: int) -> bool:
    return cycle > 0 and counter % cycle == 0


def is_real_invoice(
    *,
    piutang_per_invoice_input: float,
    accumulated_f: float,
    cycle_hit_flag: bool,
    has_invoice_text_flag: bool,
    has_jatuh_tempo: bool,
) -> tuple[bool, float, str]:
    if piutang_per_invoice_input > 0:
        return True, piutang_per_invoice_input, "I-field"
    if has_invoice_text_flag and cycle_hit_flag and accumulated_f > 0:
        return True, accumulated_f, "G-cycle"
    if cycle_hit_flag and accumulated_f > 0 and has_jatuh_tempo:
        return True, accumulated_f, "cycle-accumulated"
    return False, 0.0, "none"


# ============================================================
# Service class
# ============================================================
class InvoiceService:
    """Invoice Gate sebagai enforcement point sebelum invoice diproses."""

    def __init__(self, adapter=None):
        if adapter is None:
            from src.adapters.spreadsheet_b.transaksi import (
                BInvoiceLedgerAdapter,
            )
            adapter = BInvoiceLedgerAdapter()
        self.adapter = adapter

    # ------------------------------------------------------------------
    # API lama — tetap dipertahankan
    # ------------------------------------------------------------------
    def list_sheets(self) -> list[str]:
        return self.adapter.list_sheets()

    def list_invoices(self, sheet_name=None, *, sub_agent=None):
        if sheet_name:
            return self.adapter.batches(sheet_name, sub_agent=sub_agent)
        if hasattr(self.adapter, "all_batches"):
            batches, _ = self.adapter.all_batches(sub_agent=sub_agent)
            return batches
        sheets = self.adapter.list_sheets()
        return [
            batch
            for sheet in sheets
            for batch in self.adapter.batches(sheet, sub_agent=sub_agent)
        ]

    def list_invoices_with_meta(self, sheet_name=None, *, sub_agent=None):
        if sheet_name:
            return self.adapter.batches(sheet_name, sub_agent=sub_agent), {
                "processed": 1, "total": 1, "truncated": False,
            }
        if hasattr(self.adapter, "all_batches"):
            return self.adapter.all_batches(sub_agent=sub_agent)
        batches = self.list_invoices(None, sub_agent=sub_agent)
        return batches, {"processed": None, "total": None, "truncated": False}

    def get_invoice(self, sheet_name: str, batch_index: int, *, sub_agent=None):
        batches = self.adapter.batches(sheet_name, sub_agent=sub_agent)
        if batch_index < 1 or batch_index > len(batches):
            raise KeyError("Batch invoice tidak ditemukan")
        return batches[batch_index - 1]

    # ------------------------------------------------------------------
    # Helpers dasar (TIDAK berubah)
    # ------------------------------------------------------------------
    @staticmethod
    def _flag(value: Any, *, default: bool) -> bool:
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        text = str(value).strip().upper()
        if not text:
            return default
        if text in _TRUE_FLAGS:
            return True
        if text in _FALSE_FLAGS:
            return False
        return default

    @staticmethod
    def _raw_get(data: dict, *keys: str) -> Any:
        for key in keys:
            if key in data:
                return data[key]
        upper = {str(k).strip().upper(): v for k, v in data.items()}
        for key in keys:
            found = upper.get(str(key).strip().upper())
            if found is not None:
                return found
        return None

    @staticmethod
    def _payment_amount(record: dict) -> float:
        from src.adapters.spreadsheet_b.transaksi import pick, dec
        return float(dec(pick(record, "payment")))

    @staticmethod
    def _sum_jumlah_batch(batch_rows: list) -> float:
        from src.adapters.spreadsheet_b.transaksi import pick, dec
        total = Decimal("0")
        for r in batch_rows:
            jumlah = dec(pick(r.data, "quantity"))
            if jumlah == 0:
                k = dec(pick(r.data, "crystal"))
                s = dec(pick(r.data, "shaved"))
                h = dec(pick(r.data, "price"))
                jumlah = (k + s) * h
            total += jumlah
        return float(total)

    @staticmethod
    def _sum_pembayaran_batch(batch_rows: list) -> float:
        from src.adapters.spreadsheet_b.transaksi import pick, dec
        total = Decimal("0")
        for r in batch_rows:
            total += dec(pick(r.data, "payment"))
        return float(total)

    @staticmethod
    def _make_no_inv(nama_customer: str, kode_batch: int) -> str:
        clean = str(nama_customer or "").replace("PAK ", "").strip()
        clean = clean.replace("/", "-")
        if not clean:
            clean = "UNKWN"
        try:
            batch_num = int(kode_batch)
        except (TypeError, ValueError):
            batch_num = 0
        if batch_num < 1:
            batch_num = 1
        return f"INV/{clean}/{batch_num:03d}"

    @staticmethod
    def _row_date(record: dict):
        from src.adapters.spreadsheet_b.transaksi import pick
        from src.services.validation import parse_date
        return parse_date(pick(record, "date"))

    @staticmethod
    def _row_sub_agen(record: dict) -> str:
        from src.adapters.spreadsheet_b.transaksi import pick, exact_text
        return exact_text(pick(record, "agent", ""))
    
    @staticmethod
    def _settle_batches_fifo(batches: list[dict]) -> None:
        if not batches:
            return
        underpaid_indices: list[int] = []
        pool = 0.0
        for i, batch in enumerate(batches):
            invoice = float(batch.get("total_invoice") or 0.0)
            payment = float(batch.get("total_pembayaran") or 0.0)
            if invoice <= 0.0:
                batch["amount_paid"] = 0.0
                batch["outstanding"] = 0.0
                continue
            if payment >= invoice - _AMOUNT_EPSILON:
                batch["amount_paid"] = invoice
                batch["outstanding"] = 0.0    
                surplus = payment - invoice
                if surplus > _AMOUNT_EPSILON:
                    pool += surplus
            else:
                underpaid_indices.append(i)
                pool += payment
        for i in underpaid_indices:
            batch = batches[i]
            invoice = float(batch.get("total_invoice") or 0.0)
            if pool >= invoice - _AMOUNT_EPSILON:
                batch["amount_paid"] = invoice
                batch["outstanding"] = 0.0
                pool -= invoice
            else:
                batch["amount_paid"] = pool
                batch["outstanding"] = invoice - pool
                pool = 0.0
        cum_invoice = 0.0
        cum_payment = 0.0
        for batch in batches:
            cum_invoice += float(batch.get("total_invoice") or 0.0)
            cum_payment += float(batch.get("total_pembayaran") or 0.0)
            batch["running_balance"] = cum_invoice - cum_payment
        if pool > _AMOUNT_EPSILON:
            last = batches[-1]
            last["outstanding"] = float(last.get("outstanding") or 0.0) - pool

    # ------------------------------------------------------------------
    # LEGACY
    # ------------------------------------------------------------------
    def _detect_batches_by_jatuh_tempo(self, sub_rows: list) -> list[dict]:
        batches: list[dict] = []
        current: list = []
        for row in sub_rows:
            from src.adapters.spreadsheet_b.transaksi import pick
            from src.services.validation import parse_date
            due = parse_date(pick(row.data, "due_note"))
            current.append(row)
            if due is not None:
                batches.append({"rows": current})
                current = []
        if current:
            batches.append({"rows": current})
        return batches

    # ------------------------------------------------------------------
    # Invoice Gate (TIDAK berubah)
    # ------------------------------------------------------------------
    def evaluate_gate(self, **kwargs):
        delivery_status = str(kwargs.get("delivery_status") or "").strip().upper()
        status_validated = (
            self._flag(kwargs.get("status_validated"), default=False)
            or delivery_status == "VALIDATED"
        )
        checks = [
            (self._flag(kwargs.get("source_valid"), default=False),
             "Transaksi sumber tidak valid."),
            (status_validated, "Status delivery tidak valid."),
            (self._flag(kwargs.get("customer_valid"), default=False),
             "Customer tidak valid."),
            (self._flag(kwargs.get("vehicle_valid"), default=False),
             "Kendaraan tidak valid."),
            (self._flag(kwargs.get("rit_valid"), default=False),
             "Rit tidak valid."),
            (self._flag(kwargs.get("delivery_validated"), default=False),
             "Validasi delivery belum selesai."),
            (not self._flag(kwargs.get("has_unresolved_mismatch"), default=True),
             "Masih terdapat selisih CCTV vs pengiriman."),
            (self._flag(kwargs.get("cctv_available"), default=False),
             "Data CCTV belum tersedia."),
            (self._flag(kwargs.get("cctv_match"), default=False),
             "Data CCTV belum MATCH dengan delivery."),
            ((not self._flag(kwargs.get("required_approval"), default=True))
             or self._flag(kwargs.get("approval_valid"), default=False),
             "Approval yang diwajibkan belum selesai."),
        ]
        for ok, reason in checks:
            if not ok:
                return {"allowed": False, "status": "HOLD", "reason": reason}
        return {"allowed": True, "status": "READY",
                "reason": "Invoice Gate valid sesuai aturan."}

    def enforce_gate(self, **kwargs):
        from src.core.exceptions import BusinessRuleError
        actor = str(kwargs.get("actor_user_id") or "").strip()
        input_user = str(
            kwargs.get("input_user_id")
            or kwargs.get("created_by")
            or kwargs.get("entered_by")
            or ""
        ).strip()
        if actor and input_user and actor == input_user:
            raise BusinessRuleError(
                "Invoice HOLD: user yang menginput transaksi tidak boleh "
                "memvalidasi atau menyetujui transaksi sendiri."
            )
        result = self.evaluate_gate(**kwargs)
        if not result["allowed"]:
            raise BusinessRuleError(f"Invoice HOLD: {result['reason']}")
        return result

    process_gate = enforce_gate

    def post_invoice(self, sheet_name, batch_index, *, sub_agent=None,
                     due_date=None, due_note=None):
        from src.adapters.spreadsheet_b.transaksi import norm
        from src.core.exceptions import BusinessRuleError

        batch = self.get_invoice(sheet_name, batch_index, sub_agent=sub_agent)
        if not batch["invoice_eligible"]:
            raise BusinessRuleError(
                f"Invoice HOLD: batch ke-{batch_index} "
                f"({batch['transaction_count']} transaksi) belum genap "
                f"{batch['invoice_batch_size']}; invoice tidak dapat diterbitkan."
            )
        today = date.today()
        due = str(due_date or (today + timedelta(days=7)).isoformat())
        note = str(due_note or "").strip() or batch.get("due_note") or ""

        headers = self.adapter.client.request(
            "HEADERS", sheet_name, source="B", worksheet=sheet_name
        ) or []
        normalized = {norm(h): h for h in headers}
        fields: dict[str, Any] = {}
        if "JATUH TEMPO" in normalized:
            fields[normalized["JATUH TEMPO"]] = due
        if note and "CATATAN JATUH TEMPO" in normalized:
            fields[normalized["CATATAN JATUH TEMPO"]] = note

        persisted = False
        if fields:
            self.adapter.update_row(sheet_name, batch["end_row"], fields)
            persisted = True

        no_inv = self._make_no_inv(
            batch.get("sub_agent") or sheet_name,
            batch_index,
        )

        return {
            "invoice_id": f"{sheet_name}:{batch['end_row']}-{today:%Y%m%d}",
            "no_inv": no_inv,
            "sheet": batch["sheet"],
            "agent": batch["agent"],
            "sub_agent": batch["sub_agent"],
            "batch_index": batch_index,
            "transaction_count": batch["transaction_count"],
            "invoice_batch_size": batch["invoice_batch_size"],
            "invoice_total": batch["total"],
            "invoice_marker": batch["invoice_marker"],
            "due_date": due,
            "due_note": note,
            "payment": batch["payment"],
            "outstanding": batch["outstanding"],
            "start_row": batch["start_row"],
            "end_row": batch["end_row"],
            "record_ids": batch["record_ids"],
            "persisted": persisted,
        }

    # ------------------------------------------------------------------
    # [2.C] BUSINESS_ROWS — query murni dari view
    # ------------------------------------------------------------------
    def business_rows(self, sheet_name, *, sub_agent=None, today=None, expand=False):
        today = today or date.today()
        rows = self.adapter.rows(sheet_name)

        if sub_agent:
            target = str(sub_agent).strip()
            rows = [r for r in rows
                    if str(r.data.get("__sub_agen") or "").strip() == target]

        if not rows:
            return []

        if expand:
            return [self._to_transaction_row(r) for r in rows]

        batches: dict[str, dict] = {}
        for r in rows:
            bid = r.data.get("__batch_id")
            if not bid:
                continue
            if bid not in batches:
                batches[bid] = self._to_batch_row(r, today=today)
            raw_jt = r.data.get("CATATAN JATUH TEMPO")
            if (
                raw_jt
                and str(raw_jt).strip()
                and not batches[bid].get("tanggal_terbit_invoice")
            ):
                batches[bid]["tanggal_terbit_invoice"] = str(raw_jt).strip()
        return list(batches.values())
    
    @staticmethod
    def _pg_engine():
        from src.database.connection import pg_engine
        return pg_engine
    
    def staging_rows_range(
        self,
        sheet_name,
        start_date,
        end_date,
        *,
        sub_agent=None,
    ):

        from src.services import query_filter as _qf
        from sqlalchemy import text as _sql_text

        start_d = _qf.parse_date(start_date)
        end_d = _qf.parse_date(end_date)
        if start_d is None or end_d is None:
            raise ValueError(
                "start_date/end_date tidak valid (DD-MM-YYYY)."
            )
        if start_d > end_d:
            raise ValueError("start_date harus <= end_date.")

        where = [
            "LOWER(BTRIM(nama_agen)) = LOWER(BTRIM(:sheet))",
            "nama_agen IS NOT NULL",
            "BTRIM(nama_agen) <> ''",
        ]
        params: dict[str, Any] = {"sheet": sheet_name}
        if sub_agent:
            where.append(
                "LOWER(BTRIM(nama_customer)) = LOWER(BTRIM(:sub))"
            )
            params["sub"] = str(sub_agent).strip()

        sql = _sql_text(
            "SELECT master_id, tanggal, nama_agen, nama_customer, "
            "       kristal, serut, harga, jumlah, "
            "       pembayaran, total_invoice, status_invoice, "
            "       batch_id, catatan "
            "  FROM transaksi.staging_master "
            " WHERE " + " AND ".join(where)
        )
        with self._pg_engine().connect() as conn:
            raw_rows = [
                dict(r._mapping) for r in conn.execute(sql, params)
            ]

        out: list[dict[str, Any]] = []
        for row in raw_rows:
            d = _qf.parse_date(row.get("tanggal"))
            if d is None:
                continue
            if start_d <= d <= end_d:
                out.append(row)

        out.sort(key=lambda r: (
            str(r.get("nama_customer") or ""),
            _qf.parse_date(r.get("tanggal")) or start_d,
            int(r.get("master_id") or 0),
        ))
        return out
    
    def resolve_agen_or_customer(self, target: str) -> tuple[str | None, str | None]:
        
        import logging
        from sqlalchemy import text as _sql_text

        log = logging.getLogger(__name__)

        target = str(target or "").strip()
        if not target:
            return None, None
        low = target.lower()

        canonical: dict[str, str] = {}
        for s in self.list_sheets():
            key = str(s).strip().lower()
            if not key:
                continue
            if key not in canonical or s == str(s).strip():
                canonical[key] = s

        if low in canonical:
            return canonical[low], None

        partial_keys = [k for k in canonical if low in k]
        if len(partial_keys) == 1:
            return canonical[partial_keys[0]], None
        if len(partial_keys) > 1:
            log.info(
                "[resolve_agen_or_customer] %r ambiguous: %s",
                target, [canonical[k] for k in partial_keys],
            )
            return None, None

        try:
            with self._pg_engine().connect() as conn:
                rows = conn.execute(_sql_text("""
                    SELECT DISTINCT BTRIM(nama_agen) AS agen
                      FROM transaksi.staging_master
                     WHERE LOWER(BTRIM(nama_customer)) = LOWER(BTRIM(:t))
                       AND nama_agen IS NOT NULL
                       AND BTRIM(nama_agen) <> ''
                     ORDER BY 1
                """), {"t": target}).fetchall()
        except Exception as exc:  
            log.warning(
                "[resolve_agen_or_customer] query customer gagal "
                "target=%r: %s", target, exc,
            )
            return None, None

        agens = [str(r[0]) for r in rows if r[0]]
        if not agens:
            return None, None
        if len(agens) > 1:
            log.info(
                "[resolve_agen_or_customer] customer %r ada di %d agen "
                "(%s); pakai %r.",
                target, len(agens), agens, agens[0],
            )
        return agens[0], target.lower()

    def resolve_export_batch_id(
        self,
        sheet_name: str,
        batch_index: int | None = None,
        *,
        sub_agent: str | None = None,
        no_inv: str | None = None,
    ) -> str:
        sheet = str(sheet_name or "").strip()
        if not sheet:
            raise ValueError("sheet_name wajib diisi.")

        where: list[str] = ["LOWER(b.nama_agen) = LOWER(:sheet)"]
        params: dict[str, Any] = {"sheet": sheet}

        if batch_index is not None:
            try:
                idx = int(batch_index)
            except (TypeError, ValueError) as exc:
                raise ValueError("batch_index wajib integer.") from exc
            if idx < 1:
                raise ValueError("batch_index wajib > 0.")
            where.append("bs.batch_index = :idx")
            params["idx"] = idx

        if no_inv:
            where.append("bs.no_inv = :no_inv")
            params["no_inv"] = str(no_inv).strip()

        if sub_agent:
            where.append("bs.sub_agen = :sub")
            params["sub"] = str(sub_agent).strip()

        if len(where) == 1:
            raise ValueError(
                "Butuh minimal salah satu: batch_index atau no_inv."
            )

        sql = text(
            "SELECT bs.batch_id, bs.sub_agen, bs.batch_index, bs.no_inv "
            "  FROM transaksi.batch_summary bs "
            "  JOIN transaksi.batch b USING (batch_id) "
            f" WHERE {' AND '.join(where)} "
            " ORDER BY b.tanggal_mulai, bs.sub_agen, bs.batch_index"
        )
        with self._pg_engine().connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        if not rows:
            raise KeyError(
                f"Batch export tidak ditemukan: "
                f"sheet={sheet!r} batch_index={batch_index!r} "
                f"sub_agent={sub_agent!r} no_inv={no_inv!r}"
            )
        if len(rows) > 1:
            raise ValueError(
                f"Parameter export ambigu untuk sheet {sheet!r}: "
                f"{len(rows)} batch cocok. "
                f"Sertakan `sub_agent` atau `no_inv` yang lebih spesifik."
            )
        return str(rows[0][0])

    def export_batch_detail(self, batch_id: str) -> dict[str, Any]:
        bid = str(batch_id or "").strip()
        if not bid:
            raise ValueError("batch_id wajib diisi.")

        header_sql = text("""
            SELECT bs.batch_id, bs.sub_agen, bs.batch_index, bs.no_inv,
                   bs.total_invoice, bs.total_pembayaran, bs.amount_paid,
                   bs.outstanding, bs.running_balance, bs.is_unpaid,
                   bs.is_overpaid, bs.next_invoice_exists, bs.jatuh_tempo,
                   bs.fifo_source, bs.raw_source_marks_lunas,
                   b.nama_agen, b.nama_customer, b.termin_hari,
                   b.tanggal_mulai, b.tanggal_selesai
              FROM transaksi.batch_summary bs
              JOIN transaksi.batch b USING (batch_id)
             WHERE bs.batch_id = :bid
        """)
        items_sql = text("""
            SELECT master_id, batch_id, tanggal,
                   kristal, serut, harga, jumlah, jatuh_tempo
              FROM transaksi.staging_master
             WHERE batch_id = :bid
             ORDER BY master_id
        """)
        with self._pg_engine().connect() as conn:
            header = conn.execute(
                header_sql, {"bid": bid}
            ).mappings().first()
            items = conn.execute(
                items_sql, {"bid": bid}
            ).mappings().all()

        if header is None:
            raise KeyError(
                f"batch_id {bid!r} tidak ada di transaksi.batch_summary. "
                f"Jalankan DeriveWorker.derive_agen(<agen>, force=True) "
                f"terlebih dahulu."
            )
        return {
            "header": dict(header),
            "items":  [dict(r) for r in items],
        }

    def export_sheet_detail(
        self,
        sheet_name: str,
        *,
        sub_agent: str | None = None,
        only_unpaid: bool = True,
    ) -> dict[str, Any]:
        sheet = str(sheet_name or "").strip()
        if not sheet:
            raise ValueError("sheet_name wajib diisi.")

        where: list[str] = ["LOWER(b.nama_agen) = LOWER(:sheet)"]
        params: dict[str, Any] = {"sheet": sheet}
        if sub_agent:
            where.append("bs.sub_agen = :sub")
            params["sub"] = str(sub_agent).strip()
        if only_unpaid:
            where.append("bs.is_unpaid = TRUE")

        where_sql = " AND ".join(where)
        headers_sql = text(f"""
            SELECT bs.batch_id, bs.sub_agen, bs.batch_index, bs.no_inv,
                   bs.total_invoice, bs.total_pembayaran, bs.amount_paid,
                   bs.outstanding, bs.running_balance, bs.is_unpaid,
                   bs.is_overpaid, bs.next_invoice_exists, bs.jatuh_tempo,
                   bs.fifo_source, bs.raw_source_marks_lunas,
                   b.nama_agen, b.nama_customer, b.termin_hari,
                   b.tanggal_mulai, b.tanggal_selesai
              FROM transaksi.batch_summary bs
              JOIN transaksi.batch b USING (batch_id)
             WHERE {where_sql}
             ORDER BY b.tanggal_mulai, bs.sub_agen, bs.batch_index
        """)
        items_sql = text(f"""
            SELECT sm.master_id, sm.batch_id, sm.tanggal,
                   sm.kristal, sm.serut, sm.harga, sm.jumlah, sm.jatuh_tempo
              FROM transaksi.staging_master sm
              JOIN transaksi.batch_summary bs
                   ON bs.batch_id = sm.batch_id
              JOIN transaksi.batch b
                   ON b.batch_id = sm.batch_id
             WHERE {where_sql}
             ORDER BY b.tanggal_mulai, bs.sub_agen, bs.batch_index,
                      sm.master_id
        """)
        with self._pg_engine().connect() as conn:
            headers = [dict(r) for r in conn.execute(
                headers_sql, params
            ).mappings().all()]
            items = [dict(r) for r in conn.execute(
                items_sql, params
            ).mappings().all()]
        return {"headers": headers, "items": items}
    
    def _read_agen_termin(
        self, sheet_name: str,
    ) -> tuple[int | None, int | None]:
        try:
            with self._pg_engine().connect() as conn:
                row = conn.execute(text(
                    "SELECT termin_hari, duedate "
                    "  FROM transaksi.agen "
                    " WHERE LOWER(BTRIM(nama_agen)) = LOWER(BTRIM(:a)) "
                    " ORDER BY agen_id LIMIT 1"
                ), {"a": sheet_name}).fetchone()
        except Exception:
            return None, None
        if row is None:
            return None, None
        try:
            termin = int(row[0]) if row[0] is not None else None
            duedate = int(row[1]) if row[1] is not None else None
        except (TypeError, ValueError):
            return None, None
        return termin, duedate

    def virtual_batch_rows(
        self,
        sheet_name: str,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        sub_agent: str | None = None,
        today: date | None = None,
    ) -> list[dict[str, Any]]:
        import logging

        today = today or date.today()
        sheet = str(sheet_name or "").strip()
        if not sheet:
            return []

        meta_params: dict[str, Any] = {"agen": sheet}
        meta_where = [
            "nama_agen = :agen",
            "batch_id IS NOT NULL",
            "tanggal IS NOT NULL",
            "tanggal <> ''",
        ]
        if sub_agent:
            meta_where.append("nama_customer = :sub")
            meta_params["sub"] = str(sub_agent).strip()

        meta_sql = text(f"""
            SELECT batch_id,
                   nama_customer,
                   MIN(transaksi._to_date(tanggal))  AS first_date,
                   MAX(transaksi._to_date(tanggal))  AS last_date,
                   MIN(batch_seq)                    AS min_seq,
                   COALESCE(SUM(transaksi._to_num(jumlah)), 0)::numeric
                                                     AS total_invoice,
                   COALESCE(SUM(transaksi._to_num(pembayaran)), 0)::numeric
                                                     AS total_pembayaran
              FROM transaksi.staging_master
             WHERE {' AND '.join(meta_where)}
             GROUP BY batch_id, nama_customer
             ORDER BY nama_customer, first_date, min_seq
        """)
        try:
            with self._pg_engine().connect() as conn:
                meta_rows = conn.execute(meta_sql, meta_params).fetchall()
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "virtual_batch_rows: read staging_master gagal: %s", exc,
            )
            return []
        if not meta_rows:
            return []

        # ---------------- Group per customer + assign batch_index -------
        per_cust: dict[str, list[dict[str, Any]]] = {}
        for r in meta_rows:
            m = dict(r._mapping)
            cust = str(m.get("nama_customer") or "").strip()
            if not cust:
                continue
            per_cust.setdefault(cust, []).append(m)

        for cust, batches in per_cust.items():
            batches.sort(key=lambda b: (
                b["first_date"] or date.min,
                b["min_seq"] if b["min_seq"] is not None else 0,
            ))
            for i, b in enumerate(batches):
                b["batch_index"] = i + 1
                b["no_inv"] = self._make_no_inv(cust, i + 1)
                b["next_invoice_exists"] = (i < len(batches) - 1)

        # ---------------- Filter target batches -------------------------
        targets: list[tuple[str, dict[str, Any]]] = []
        for cust, batches in per_cust.items():
            for b in batches:
                fd = b["first_date"]
                if date_from is not None and (fd is None or fd < date_from):
                    continue
                if date_to is not None and (fd is None or fd > date_to):
                    continue
                targets.append((cust, b))

        if not targets:
            return []

        targets_by_cust: dict[str, list[dict[str, Any]]] = {}
        for cust, b in targets:
            targets_by_cust.setdefault(cust, []).append(b)

        termin_hari, duedate = self._read_agen_termin(sheet)

        from src.services import invoice_status_service as _iss

        out: list[dict[str, Any]] = []

        for cust, batches in targets_by_cust.items():
            batches.sort(key=lambda b: b["batch_index"])

            settlement: list[dict[str, Any]] = []
            for b in batches:
                total_inv = float(b["total_invoice"] or 0)
                total_byr = float(b["total_pembayaran"] or 0)
                settlement.append({
                    "batch_id": b["batch_id"],
                    "batch_index": b["batch_index"],
                    "total_invoice": total_inv,
                    "total_pembayaran": total_byr,
                    "next_invoice_exists": bool(b["next_invoice_exists"]),
                    "raw_source_marks_lunas": False,
                    "amount_paid": 0.0,
                    "outstanding": 0.0,
                    "running_balance": 0.0,
                })

            # raw_source_marks_lunas dari status_invoice baris terakhir
            if batches:
                bid_list = [b["batch_id"] for b in batches]
                with self._pg_engine().connect() as conn:
                    last_rows = conn.execute(text(
                        "SELECT DISTINCT ON (batch_id) "
                        "       batch_id, status_invoice "
                        "  FROM transaksi.staging_master "
                        " WHERE batch_id = ANY(:bids) "
                        " ORDER BY batch_id, master_id DESC"
                    ), {"bids": bid_list}).fetchall()
                source_status_map: dict[str, str] = {
                    str(r[0]): str(r[1] or "").strip().upper()
                    for r in last_rows
                }
            else:
                source_status_map = {}
            for sb in settlement:
                src = source_status_map.get(sb["batch_id"], "")
                sb["raw_source_marks_lunas"] = "LUNAS" in src

            self._settle_batches_fifo(settlement)

            for b, sb in zip(batches, settlement):
                # jatuh_tempo = last_date + termin_hari + duedate
                if (
                    b["last_date"] is not None
                    and termin_hari is not None
                ):
                    jt_d = b["last_date"] + timedelta(
                        days=int(termin_hari) + int(duedate or 0),
                    )
                    jt_iso: str | None = jt_d.isoformat()
                else:
                    jt_d = None
                    jt_iso = None

                status = _iss.compute_invoice_status(
                    total_invoice=sb["total_invoice"],
                    outstanding=sb["outstanding"],
                    amount_paid=sb["amount_paid"],
                    due_date=jt_d,
                    evaluation_date=today,
                    next_invoice_exists=sb["next_invoice_exists"],
                )
                catatan = _iss.invoice_catatan(
                    status,
                    outstanding=sb["outstanding"],
                    total_pembayaran=sb["total_pembayaran"],
                    running_balance=sb["running_balance"],
                )

                first_iso = (
                    b["first_date"].isoformat() if b["first_date"] else ""
                )
                last_iso = (
                    b["last_date"].isoformat() if b["last_date"] else None
                )

                out.append({
                    "sheet":                  sheet,
                    "agen":                   sheet,
                    "sub_agen":               cust,
                    "nama_customer":          cust,
                    "batch_id":               sb["batch_id"],
                    "batch_index":            sb["batch_index"],
                    "no_inv":                 b["no_inv"],
                    "transaction_count":      None,  # lihat detail
                    "tanggal":                first_iso,
                    "tanggal_awal":           first_iso or None,
                    "tanggal_akhir":          last_iso,
                    "kristal":                None,
                    "serut":                  None,
                    "harga":                  None,
                    "jumlah":                 sb["total_invoice"],
                    "total_invoice":          sb["total_invoice"],
                    "pembayaran":             sb["total_pembayaran"],
                    "total":                  (
                        sb["total_invoice"] - sb["total_pembayaran"]
                    ),
                    "amount_paid":            sb["amount_paid"],
                    "fifo_outstanding":       sb["outstanding"],
                    "running_balance":        sb["running_balance"],
                    "outstanding":            sb["outstanding"],
                    "jatuh_tempo":            jt_iso,
                    "tanggal_terbit_invoice": last_iso,
                    "status":                 status,
                    "catatan":                catatan,
                    "warning":                _iss.invoice_warning(status),
                    "validasi_pembayaran":    (
                        "OK" if sb["outstanding"] <= 0.001 else "SELISIH"
                    ),
                    "is_unpaid":              sb["outstanding"] > 0.001,
                    "status_pelunasan":       _iss.status_pelunasan(
                        sb["outstanding"],
                    ),
                    "fifo_source":            (
                        "SOURCE_CONFLICT"
                        if sb["raw_source_marks_lunas"]
                        and sb["outstanding"] > 0.001
                        else "VIRTUAL"
                    ),
                    "_virtual":               True,
                })

        return out

    def virtual_batch_detail(
        self,
        sheet_name: str,
        batch_id: str,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        sheet = str(sheet_name or "").strip()
        bid = str(batch_id or "").strip()
        if not sheet or not bid:
            raise ValueError("sheet_name dan batch_id wajib diisi.")

        params: dict[str, Any] = {"agen": sheet, "bid": bid}
        where = [
            "nama_agen = :agen",
            "batch_id = :bid",
            "tanggal IS NOT NULL",
            "tanggal <> ''",
        ]
        if date_from is not None:
            where.append("transaksi._to_date(tanggal) >= :date_from")
            params["date_from"] = date_from
        if date_to is not None:
            where.append("transaksi._to_date(tanggal) <= :date_to")
            params["date_to"] = date_to

        items_sql = text(f"""
            SELECT master_id, batch_id, tanggal,
                   kristal, serut, harga, jumlah, jatuh_tempo
              FROM transaksi.staging_master
             WHERE {' AND '.join(where)}
             ORDER BY master_id
        """)
        with self._pg_engine().connect() as conn:
            items = conn.execute(items_sql, params).fetchall()

        if not items:
            raise KeyError(
                f"Batch virtual {bid!r} tidak ditemukan untuk sheet "
                f"{sheet!r} range=({date_from}, {date_to})"
            )

        # Header diambil dari virtual_batch_rows() agar shape KONSISTEN
        all_headers = self.virtual_batch_rows(
            sheet, date_from=date_from, date_to=date_to,
        )
        header = next(
            (h for h in all_headers if h["batch_id"] == bid), None,
        )
        if header is None:
            raise KeyError(
                f"Header virtual batch {bid!r} tidak ditemukan untuk "
                f"sheet {sheet!r}."
            )
        return {
            "header": header,
            "items":  [dict(r._mapping) for r in items],
        }

    
    def _to_batch_row(self, ledger_row, *, today: date | None = None) -> dict:
        d = ledger_row.data
        today = today or date.today()

        from src.services import invoice_status_service as _iss

        status = _iss.compute_invoice_status(
            total_invoice=float(d.get("__total_invoice") or 0),
            outstanding=float(d.get("__outstanding") or 0),
            amount_paid=float(d.get("__amount_paid") or 0),
            due_date=self._safe_iso_to_date(d.get("__jatuh_tempo")),
            evaluation_date=today,
            next_invoice_exists=bool(d.get("__next_invoice_exists")),
        )
    
        catatan = _iss.invoice_catatan(
            status,
            outstanding=float(d.get("__outstanding") or 0),
            total_pembayaran=float(d.get("__total_pembayaran") or 0),
            running_balance=float(d.get("__running_balance") or 0),
        )
        warning = _iss.invoice_warning(status)
        
        return {
            "sheet":               ledger_row.sheet,
            "agen":                ledger_row.sheet,
            "sub_agen":            (d.get("__sub_agen")
                                    or d.get("__nama_customer")
                                    or self._row_sub_agen(d)),
            "nama_customer":       (d.get("__sub_agen")
                                    or d.get("__nama_customer")),
            "batch_id":            d.get("__batch_id"),
            "batch_index":         int(d.get("__batch_index") or 0),
            "no_inv":              d.get("__no_inv"),
            "transaction_count":   int(d.get("__transaction_count") or 0),
            "tanggal":             d.get("TANGGAL"),
            "tanggal_awal":        d.get("__tanggal_awal"),
            "tanggal_akhir":       d.get("__tanggal_akhir"),
            "kristal":             d.get("KRISTAL"),
            "serut":               d.get("SERUT"),
            "harga":               d.get("HARGA"),
            "jumlah":              d.get("__total_invoice"),
            "total_invoice":       float(d.get("__total_invoice") or 0),
            "pembayaran":          float(d.get("__total_pembayaran") or 0),
            "total":               float(d.get("__total_invoice") or 0)
                                   - float(d.get("__total_pembayaran") or 0),
            "amount_paid":         float(d.get("__amount_paid") or 0),
            "fifo_outstanding":    float(d.get("__outstanding") or 0),
            "running_balance":     float(d.get("__running_balance") or 0),
            "outstanding":         float(d.get("__outstanding") or 0),
            "jatuh_tempo":         d.get("__jatuh_tempo"),
            "tanggal_terbit_invoice": (
                d.get("__tanggal_akhir") or d.get("CATATAN JATUH TEMPO")
            ),
            "status":              status,
            "catatan":             catatan,
            "warning":             warning,
            "validasi_pembayaran": "OK" if not d.get("__is_unpaid") else "SELISIH",
            "is_unpaid":           bool(d.get("__is_unpaid")),
            "status_pelunasan":    _iss.status_pelunasan(
                float(d.get("__outstanding") or 0),
            ),
            "fifo_source":         d.get("__fifo_source"),
        }
    @staticmethod
    def _safe_iso_to_date(value):
        """Parse date ISO/DD-MM-YYYY → date | None (fail-soft)."""
        if value in (None, ""):
            return None
        if isinstance(value, date):
            return value
        from src.services.query_filter import parse_date as _pd
        return _pd(value, serial=True)

    def _to_transaction_row(self, ledger_row) -> dict[str, Any]:
        """Per transaksi — field batch di-broadcast."""
        d = ledger_row.data
        return {
            "sheet":          ledger_row.sheet,
            "sub_agen":       (d.get("__sub_agen")
                               or d.get("__nama_customer")
                               or self._row_sub_agen(d)),
            "nama_customer":  d.get("__nama_customer"),
            "batch_id":       d.get("__batch_id"),
            "batch_index":    int(d.get("__batch_index") or 0),
            "no_inv":         d.get("__no_inv"),
            "tanggal":        d.get("TANGGAL"),
            "kristal":        d.get("KRISTAL"),
            "serut":          d.get("SERUT"),
            "harga":          d.get("HARGA"),
            "jumlah":         d.get("JUMLAH"),
            "total":          d.get("PIUTANG PER INVOICE"),
            "jatuh_tempo":    d.get("__jatuh_tempo"),
            "outstanding":    float(d.get("__outstanding") or 0),
            "is_unpaid":      bool(d.get("__is_unpaid")),
        }

    # ------------------------------------------------------------------
    # SHORTCUTS
    # ------------------------------------------------------------------
    def due_today(self):
        return self._render_list_from_view("due_today", "Hari Ini")

    def due_soon(self, days: int | None = None):
        n = days if days is not None else 30
        return self._render_list_from_view("due_soon", f"{n} Hari Ke Depan")

    def unpaid_list(self):
        return self._render_list_from_view("unpaid", "Semua")

    def _render_list_from_view(self, mode: str, label: str):
        """Render daftar invoice dari view (compact) — semua time-aware di view."""
        rows: list[dict] = []
        for sheet in self.list_sheets():
            try:
                rows.extend(self.business_rows(sheet))
            except Exception:
                continue
        if mode == "unpaid":
            rows = [r for r in rows if r.get("is_unpaid")]
        elif mode == "due_today":
            today_iso = date.today().isoformat()
            rows = [r for r in rows
                    if str(r.get("jatuh_tempo") or "")[:10] == today_iso
                    and r.get("is_unpaid")]
        elif mode == "due_soon":
            cutoff = date.today() + timedelta(days=30)
            rows = [r for r in rows
                    if r.get("jatuh_tempo")
                    and date.fromisoformat(str(r["jatuh_tempo"])[:10]) <= cutoff
                    and r.get("is_unpaid")]
        return {"status": "SUCCESS", "rows": rows, "label": label}

class InvoiceEntityService:
    """Service untuk entitas `transaksi.invoice` (editable + state machine).

    State machine: DRAFT → ADJUSTED → CONFIRMED → LOCKED.
    Edit tanggal: hanya saat DRAFT/ADJUSTED.
    Status AUTO: recompute dari batch_summary pada setiap read.
    Status MANUAL: hanya LUNAS, wajib reason (dicatat di history).
    """

    _EPS = 0.001

    def __init__(self, engine=None):
        if engine is None:
            from src.database.connection import pg_engine
            engine = pg_engine
        self._engine = engine

    # ----------------------------------------------------------------
    # READ
    # ----------------------------------------------------------------
    def list_entities(self, *, state=None, agen=None, only_pending=False):
        sql = (
            "SELECT invoice_id, batch_id, agen_nama, nama_customer, "
            "       tanggal_mulai, tanggal_selesai, "
            "       config_snapshot_id, termin_hari, batching_is_calendar, "
            "       total, status_pembayaran, status_source, total_dibayar, "
            "       state, created_at, created_by, updated_at, updated_by, "
            "       confirmed_at, confirmed_by, locked_at, locked_by "
            "  FROM transaksi.invoice WHERE 1=1"
        )
        params = {}
        if state:
            sql += " AND state = :st"
            params["st"] = str(state).strip().upper()
        if agen:
            sql += " AND LOWER(agen_nama) = LOWER(:ag)"
            params["ag"] = str(agen).strip()
        if only_pending:
            sql += " AND state IN ('DRAFT','ADJUSTED')"
        sql += " ORDER BY created_at ASC"
        from sqlalchemy import text
        with self._engine.connect() as conn:
            rows = conn.execute(text(sql), params).fetchall()
            out = []
            for r in rows:
                m = dict(r._mapping)
                if m["state"] != "LOCKED":
                    auto_st, auto_paid, auto_total = (
                        self._compute_auto_status_from(
                            conn, m["batch_id"],
                        )
                    )
                    if auto_total is not None:
                        m["total"] = auto_total
                        m["total_dibayar"] = auto_paid
                    if m["status_source"] == "AUTO" and auto_st is not None:
                        m["status_pembayaran"] = auto_st
                out.append(m)
            return out

    def get_entity(self, invoice_id):
        from sqlalchemy import text
        with self._engine.connect() as conn:
            row = conn.execute(text("""
                SELECT invoice_id, batch_id, agen_nama, nama_customer,
                       tanggal_mulai, tanggal_selesai, config_snapshot_id,
                       termin_hari, batching_is_calendar, total,
                       status_pembayaran, status_source, total_dibayar,
                       state, created_at, created_by, updated_at, updated_by,
                       confirmed_at, confirmed_by, locked_at, locked_by
                  FROM transaksi.invoice WHERE invoice_id = :inv
            """), {"inv": invoice_id}).fetchone()
            if not row:
                return None
            m = dict(row._mapping)
            if m["state"] != "LOCKED":
                auto_st, auto_paid, auto_total = (
                    self._compute_auto_status_from(conn, m["batch_id"])
                )
                if auto_total is not None:
                    m["total"] = auto_total
                    m["total_dibayar"] = auto_paid
                if m["status_source"] == "AUTO" and auto_st is not None:
                    m["status_pembayaran"] = auto_st
            return m
    
    @staticmethod
    def _compute_auto_status_from(conn, batch_id):
        """Return (status, total_paid, total_invoice).

        [FIX-STALE-TOTAL] `total_invoice` di-return agar pemanggil dapat
        me-refresh `m["total"]` dari `batch_summary` — sumber tunggal
        Σjumlah transaksi (sesuai prompt: "total dari Σjumlah transaksi
        yang masih dalam invoice"). Menjaga konsistensi bila baris
        `transaksi.invoice` dibuat sebelum batch_summary termaterialisasi.
        """
        if not batch_id:
            return None, 0.0, None
        from sqlalchemy import text
        row = conn.execute(text("""
            SELECT total_invoice, total_pembayaran
            FROM transaksi.batch_summary WHERE batch_id = :bid
        """), {"bid": batch_id}).fetchone()
        if not row or row[0] is None:
            return None, 0.0, None
        total = float(row[0] or 0)
        paid = float(row[1] or 0)
        eps = 0.001
        if paid < eps:
            return "BELUM_BAYAR", paid, total
        if paid < total - eps:
            return "KURANG_BAYAR", paid, total
        if paid > total + eps:
            return "LEBIH_BAYAR", paid, total
        return "LUNAS", paid, total

    # ----------------------------------------------------------------
    # EDIT TANGGAL
    # ----------------------------------------------------------------
    def edit_dates(
        self, invoice_id, *,
        new_start, new_end, reason, user_id,
    ):
        reason = str(reason or "").strip()
        if not reason:
            raise ValueError("reason wajib diisi untuk edit tanggal.")

        from src.services.query_filter import parse_date as _pd
        new_start_d = _pd(new_start) if new_start else None
        new_end_d = _pd(new_end) if new_end else None
        if new_start_d and new_end_d and new_start_d > new_end_d:
            raise ValueError("tanggal_mulai harus <= tanggal_selesai.")

        from sqlalchemy import text
        with self._engine.begin() as conn:
            row = conn.execute(text("""
                SELECT invoice_id, agen_nama, nama_customer,
                       state, tanggal_mulai, tanggal_selesai
                  FROM transaksi.invoice
                 WHERE invoice_id = :inv FOR UPDATE
            """), {"inv": invoice_id}).fetchone()
            if not row:
                raise KeyError(f"Invoice {invoice_id} tidak ditemukan.")
            if row.state not in ("DRAFT", "ADJUSTED"):
                raise ValueError(
                    f"Edit tanggal hanya saat DRAFT/ADJUSTED "
                    f"(state saat ini: {row.state})."
                )

            if new_start_d and new_end_d:
                self._assert_no_overlap(
                    conn,
                    agen=row.agen_nama, customer=row.nama_customer,
                    start=new_start_d, end=new_end_d,
                    exclude_id=invoice_id,
                )

            new_state = (
                "ADJUSTED" if row.state == "DRAFT" else row.state
            )
            conn.execute(text("""
                UPDATE transaksi.invoice
                   SET tanggal_mulai   = :ns,
                       tanggal_selesai = :ne,
                       state           = :st,
                       updated_at      = now(),
                       updated_by      = :u
                 WHERE invoice_id = :inv
            """), {
                "ns": new_start_d, "ne": new_end_d,
                "st": new_state, "u": user_id, "inv": invoice_id,
            })

            self._record_history(
                conn, invoice_id, user_id=user_id,
                change_kind="DATE_EDIT", reason=reason,
                old_start=row.tanggal_mulai, new_start=new_start_d,
                old_end=row.tanggal_selesai, new_end=new_end_d,
            )

        return self.get_entity(invoice_id)

    def _assert_no_overlap(
        self, conn, *, agen, customer, start, end, exclude_id,
    ):
        from sqlalchemy import text
        query = """
            SELECT invoice_id, state, tanggal_mulai, tanggal_selesai
            FROM transaksi.invoice
            WHERE LOWER(agen_nama) = LOWER(CAST(:ag AS TEXT))
            AND (
                    CAST(:cust AS TEXT) IS NULL
                    OR LOWER(COALESCE(nama_customer,''))
                    = LOWER(CAST(:cust AS TEXT))
            )
            AND invoice_id <> CAST(:inv AS TEXT)
            AND tanggal_mulai IS NOT NULL
            AND tanggal_selesai IS NOT NULL
            AND daterange(tanggal_mulai, tanggal_selesai, '[]')
                && daterange(CAST(:start AS DATE),
                                CAST(:end AS DATE), '[]')
        """
        row = conn.execute(text(query), {
            "ag": agen, "cust": customer,
            "inv": exclude_id, "start": start, "end": end,
        }).fetchone()
        if row:
            raise ValueError(
                f"Rentang tanggal bertabrakan dengan invoice "
                f"{row[0]} (state={row[1]}, {row[2]}..{row[3]})."
            )

    # ----------------------------------------------------------------
    # STATUS
    # ----------------------------------------------------------------
    def set_manual_status(
        self, invoice_id, *, new_status, reason, user_id,
    ):
        reason = str(reason or "").strip()
        if not reason:
            raise ValueError("reason wajib diisi untuk manual status.")
        new_status = str(new_status or "").strip().upper()
        if new_status != "LUNAS":
            raise ValueError(
                "Manual override hanya mendukung status LUNAS "
                "(sesuai prompt_editable_invoice.txt)."
            )

        from sqlalchemy import text
        with self._engine.begin() as conn:
            row = conn.execute(text("""
                SELECT state, status_pembayaran, status_source
                  FROM transaksi.invoice
                 WHERE invoice_id = :inv FOR UPDATE
            """), {"inv": invoice_id}).fetchone()
            if not row:
                raise KeyError(f"Invoice {invoice_id} tidak ditemukan.")
            if row.state == "LOCKED":
                raise ValueError(
                    "Invoice LOCKED tidak dapat diubah statusnya."
                )

            conn.execute(text("""
                UPDATE transaksi.invoice
                   SET status_pembayaran = :st,
                       status_source     = 'MANUAL',
                       updated_at        = now(),
                       updated_by        = :u
                 WHERE invoice_id = :inv
            """), {"st": new_status, "u": user_id, "inv": invoice_id})

            self._record_history(
                conn, invoice_id, user_id=user_id,
                change_kind="STATUS_MANUAL", reason=reason,
                old_status=row.status_pembayaran, new_status=new_status,
                old_source=row.status_source, new_source="MANUAL",
            )

        return self.get_entity(invoice_id)

    def reset_to_auto(self, invoice_id, *, reason, user_id):
        reason = str(reason or "").strip()
        if not reason:
            raise ValueError("reason wajib diisi.")
        from sqlalchemy import text
        with self._engine.begin() as conn:
            row = conn.execute(text("""
                SELECT state, status_pembayaran, status_source
                  FROM transaksi.invoice
                 WHERE invoice_id = :inv FOR UPDATE
            """), {"inv": invoice_id}).fetchone()
            if not row:
                raise KeyError(f"Invoice {invoice_id} tidak ditemukan.")
            if row.state == "LOCKED":
                raise ValueError("Invoice LOCKED tidak dapat diubah.")
            conn.execute(text("""
                UPDATE transaksi.invoice
                   SET status_source = 'AUTO',
                       updated_at    = now(),
                       updated_by    = :u
                 WHERE invoice_id = :inv
            """), {"u": user_id, "inv": invoice_id})
            self._record_history(
                conn, invoice_id, user_id=user_id,
                change_kind="STATUS_RESET_AUTO", reason=reason,
                old_status=row.status_pembayaran, new_status=None,
                old_source=row.status_source, new_source="AUTO",
            )
        return self.get_entity(invoice_id)

    # ----------------------------------------------------------------
    # STATE MACHINE
    # ----------------------------------------------------------------
    def confirm(self, invoice_id, *, user_id, reason=""):
        from sqlalchemy import text
        with self._engine.begin() as conn:
            row = conn.execute(text("""
                SELECT state, tanggal_mulai, tanggal_selesai
                  FROM transaksi.invoice
                 WHERE invoice_id = :inv FOR UPDATE
            """), {"inv": invoice_id}).fetchone()
            if not row:
                raise KeyError(f"Invoice {invoice_id} tidak ditemukan.")
            if row.state not in ("DRAFT", "ADJUSTED"):
                raise ValueError(
                    f"CONFIRM hanya dari DRAFT/ADJUSTED "
                    f"(state: {row.state})."
                )
            if not row.tanggal_mulai or not row.tanggal_selesai:
                raise ValueError(
                    "tanggal_mulai & tanggal_selesai wajib terisi "
                    "sebelum CONFIRM."
                )

            conn.execute(text("""
                UPDATE transaksi.invoice
                   SET state        = 'CONFIRMED',
                       confirmed_at = now(),
                       confirmed_by = :u,
                       updated_at   = now(),
                       updated_by   = :u
                 WHERE invoice_id = :inv
            """), {"u": user_id, "inv": invoice_id})

            self._record_history(
                conn, invoice_id, user_id=user_id,
                change_kind="CONFIRM", reason=reason,
            )

        return self.get_entity(invoice_id)

    def lock(self, invoice_id, *, user_id, reason=""):
        from sqlalchemy import text
        with self._engine.begin() as conn:
            row = conn.execute(text("""
                SELECT state, status_source, status_pembayaran, batch_id
                  FROM transaksi.invoice
                 WHERE invoice_id = :inv FOR UPDATE
            """), {"inv": invoice_id}).fetchone()
            if not row:
                raise KeyError(f"Invoice {invoice_id} tidak ditemukan.")
            if row.state != "CONFIRMED":
                raise ValueError(
                    f"LOCK hanya dari CONFIRMED (state: {row.state})."
                )

            if row.status_source == "MANUAL":
                final_status = row.status_pembayaran
                final_paid = self._read_paid_from_summary(
                    conn, row.batch_id,
                )
            else:                
                auto_st, auto_paid, _auto_total = (
                    self._compute_auto_status_from(conn, row.batch_id)
                )
                final_status = auto_st or "BELUM_BAYAR"
                final_paid = auto_paid or 0.0

            conn.execute(text("""
                UPDATE transaksi.invoice
                   SET state             = 'LOCKED',
                       status_pembayaran = :st,
                       total_dibayar     = :pd,
                       locked_at         = now(),
                       locked_by         = :u,
                       updated_at        = now(),
                       updated_by        = :u
                 WHERE invoice_id = :inv
            """), {
                "st": final_status, "pd": final_paid,
                "u": user_id, "inv": invoice_id,
            })

            self._record_history(
                conn, invoice_id, user_id=user_id,
                change_kind="LOCK", reason=reason,
                old_status=row.status_pembayaran,
                new_status=final_status,
            )

        return self.get_entity(invoice_id)

    @staticmethod
    def _read_paid_from_summary(conn, batch_id):
        if not batch_id:
            return 0.0
        from sqlalchemy import text
        row = conn.execute(text(
            "SELECT total_pembayaran FROM transaksi.batch_summary "
            "WHERE batch_id = :bid"
        ), {"bid": batch_id}).fetchone()
        return float(row[0] or 0) if row else 0.0

    # ----------------------------------------------------------------
    # HISTORY
    # ----------------------------------------------------------------
    @staticmethod
    def _record_history(conn, invoice_id, *, user_id, change_kind,
                        reason="", old_status=None, new_status=None,
                        old_source=None, new_source=None,
                        old_start=None, new_start=None,
                        old_end=None, new_end=None):
        from sqlalchemy import text
        conn.execute(text("""
            INSERT INTO transaksi.invoice_status_history
                (invoice_id, changed_by, change_kind,
                 old_status, new_status, old_source, new_source,
                 old_start, new_start, old_end, new_end, reason)
            VALUES
                (:inv, :u, :kind,
                 :os, :ns, :osrc, :nsrc,
                 :ost, :nst, :oend, :nend, :r)
        """), {
            "inv": invoice_id, "u": user_id, "kind": change_kind,
            "os": old_status, "ns": new_status,
            "osrc": old_source, "nsrc": new_source,
            "ost": old_start, "nst": new_start,
            "oend": old_end, "nend": new_end,
            "r": reason or None,
        })

    def list_history(self, invoice_id):
        from sqlalchemy import text
        with self._engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT history_id, changed_at, changed_by, change_kind,
                       old_status, new_status, old_source, new_source,
                       old_start, new_start, old_end, new_end, reason
                  FROM transaksi.invoice_status_history
                 WHERE invoice_id = :inv
                 ORDER BY changed_at DESC
            """), {"inv": invoice_id}).fetchall()
        return [dict(r._mapping) for r in rows]



__all__ = [
    "InvoiceService", "InvoiceEntityService",
    "DEFAULT_CYCLE", "MIN_CYCLE", "MAX_CYCLE",
    "detect_cycle_from_h", "has_invoice_text", "cycle_hit",
    "is_real_invoice",
]