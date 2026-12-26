# /home/nitesane98/Documents/Sistadim-ERP/src/adapters/spreadsheet_b/transaksi.py
"""PostgreSQL-native transaksi.

Interface publik IDENTIK dengan versi Sheets-based sebelumnya.

[REFACTOR-OPSI-B] `_PGBridge._read()` sekarang membaca SELURUH field
`__*` dari v_ledger_b (proyeksi `batch_summary` yang dimaterialisasi
oleh `DeriveWorker`). `InvoiceService.business_rows()` menjadi query
murni — tidak ada re-chunking, FIFO settlement, atau override
`source_marks_lunas` di layer adapter maupun service.

[FIX-TERMIN-OVERRIDE] `__termin_hari` (agen menang atas batch) tetap
disediakan untuk `resolve_cycle` legacy (dipakai Invoice Gate).

[FIX-A3-JATUH-TEMPO] `JATUH TEMPO` = `jatuh_tempo_computed`
(tanggal_mulai + termin_hari). `CATATAN JATUH TEMPO` (tanggal terbit
invoice) tetap sebagai field terpisah.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import text

from src.config.settings import settings
from src.core.exceptions import GatewayError
from src.database.connection import pg_engine

log = logging.getLogger(__name__)

_DERIVE_COOLDOWN_SECONDS: float = 30.0
_DERIVE_COOLDOWN_LOCK = threading.Lock()
_DERIVE_COOLDOWN: dict[str, float] = {}


AGENT_SHEETS = (
    "PAK OVRAL", "BLOK M", "THAMRINE DEPAN", "CIPONDOH GROUP", "CITRA",
    "KAMAL", "MENCENG 3", "ACONG GROUP", "THAMRINE CITY", "CHARLES",
    "KOMPLEK GARUDA ALI", "DADAP", "GRAHA", "Group Maksum", "DLL",
    "Petamburan 2 murni", "Puspitex", "M1", "DURI KOSAMBI",
    "CENGKARENG 2", "DIRA", "HAUS", "Haus Mecca", "JUS ANTARA",
    "MIE GACOAN KAMLAY", "KEMANGGISAN BARU", "OIP", "OIP AMBIL",
    "PETAMBURAN B", "PETAMBURAN A", "KAPUK", "SENO", "RAWA BOKOR",
    "PETAMBURAN 2", "PETAMBURAN 3", "TEBET", "KAMLAY",
    "KEMBANGAN LAMA", "PETAMBURAN 2 SEJUK", "PETAMBURAN 3 SEJUK",
    "RS MITRA", "KEMBANGAN BARU 1", "NAWI", "KEBON JERUK", "SEWAN",
    "KEMBANGAN BARU HAMBALI", "KEMANGGISAN LAMA", "SRENGSENG 2",
    "JOGLO", "BETAWI ( RUKO )", "KEBAYORAN LAMA", "MAMPANG",
    "MENCENG 5", "RAWA BOKOR ", "TAMBORA", "ALAZOM", "SLIPI BARU",
    "PAK MAKSUM", "AHO", "Sollmarina", "Balkot 1", "Ps baru",
    "Helen Night", "Kopi Pilano", "BILYARD", "DUMPIT", "THOMAS",
    "Menceng 1", "Janji Jiwa Areopolis", "Janji Jiwa Garuda",
    "KOMPLEK GARUDA ALI 2", "CHARLES 2",
)

CIPONDOH_SUB_AGENTS = (
    "CIPONDOH", "PORTAL", "PEREMPATAN CILEDUG", "CILEDUG", "CILEDUG 2",
)

HEADER_ALIASES = {
    "date": (
        "TANGGAL", "TANGGAL INVOICE", "TGL", "DATE",
        "TANGGAL TRANSAKSI", "TANGGAL PENJUALAN",
    ),
    "agent": ("AGEN", "SUB AGEN", "SUB-AGEN", "NAMA AGEN", "NAMA CUSTOMER"),
    "crystal": ("KRISTAL", "ES KRISTAL", "QTY KRISTAL", "KRISTAL (SAK)"),
    "shaved": ("SERUT", "ES SERUT", "QTY SERUT", "SERUT (SAK)"),
    "price": ("HARGA", "HARGA SATUAN", "HARGA PER UNIT", "HARGA/UNIT"),
    "quantity": (
        "JUMLAH", "JUMLAH PENJUALAN", "JUMLAH TRANSAKSI",
        "TOTAL", "TOTAL PENJUALAN", "NILAI",
    ),
    "invoice_marker": (
        "JATUH TEMPO / PENERBITAN INVOICE",
        "JATUH TEMPO", "PENERBITAN INVOICE", "STATUS INVOICE",
    ),
    "due_note": (
        "CATATAN JATUH TEMPO", "CATATAN JATUH",
        "DUE DATE", "TANGGAL JATUH TEMPO",
    ),
    "invoice_receivable": (
        "PIUTANG PER INVOICE", "PIUTANG PER-INVOICE",
        "PIUTANG/INVOICE", "PIUTANG INVOICE",
    ),
    "payment": (
        "PEMBAYARAN", "BAYAR", "PEMBAYARAN DITERIMA", "JUMLAH BAYAR",
    ),
    "running_receivable": (
        "PIUTANG BERJALAN", "PIUTANG BERJALAN (RP)", "SALDO PIUTANG",
    ),
    "delivery_mode": ("AMBIL/KIRIM", "AMBIL / KIRIM", "JENIS PENGIRIMAN"),
    "commission_rate": ("Komisi", "KOMISI (%)", "RATE KOMISI"),
    "commission_amount": ("Komisi Nominal", "KOMISI NOMINAL"),
    "commission_balance": ("Saldo Komisi", "SALDO KOMISI"),
    "commission_paid": ("Komisi Cair", "KOMISI CAIR"),
}


def norm(s: Any) -> str:
    return " ".join(str(s or "").strip().upper().split())


def exact_text(s: Any) -> str:
    return str(s or "").strip()


def dec(v: Any) -> Decimal:
    if v is None or v == "":
        return Decimal("0")
    if isinstance(v, Decimal):
        return v
    if isinstance(v, bool):
        return Decimal("0")
    if isinstance(v, (int, float)):
        try:
            return Decimal(str(v))
        except InvalidOperation:
            return Decimal("0")

    text_ = str(v).strip()
    if not text_:
        return Decimal("0")

    for token in ("Rp", "rp", "RP", "IDR", "idr", "Rp.", "rp."):
        text_ = text_.replace(token, "")
    text_ = text_.strip()

    clean = "".join(c for c in text_ if c.isdigit() or c in ".,-")
    if not clean or clean in {"-", ".", ",", "-.", "-,"}:
        return Decimal("0")

    if "." in clean and "," in clean:
        if clean.rfind(".") > clean.rfind(","):
            clean = clean.replace(",", "")
        else:
            clean = clean.replace(".", "").replace(",", ".")
    elif "." in clean:
        parts = clean.split(".")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            clean = clean.replace(".", "")
    elif "," in clean:
        parts = clean.split(",")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            clean = clean.replace(",", "")
        else:
            clean = clean.replace(",", ".")

    try:
        return Decimal(clean)
    except InvalidOperation:
        return Decimal("0")


def pick(row: dict[str, Any], key: str, default=None):
    for h in HEADER_ALIASES[key]:
        if h in row:
            return row[h]
    normalized = {norm(k): v for k, v in row.items()}
    for h in HEADER_ALIASES[key]:
        nh = norm(h)
        if nh in normalized:
            return normalized[nh]
    if key == "date":
        for header, value in row.items():
            header_norm = norm(header)
            if "TANGGAL" in header_norm or header_norm == "DATE":
                return value
    return default


def row_total(row: dict[str, Any]) -> Decimal:
    quantity = dec(pick(row, "quantity"))
    if quantity != 0:
        return quantity
    return dec(pick(row, "price")) * (
        dec(pick(row, "crystal")) + dec(pick(row, "shaved"))
    )


# ============================================================
# Bridge PostgreSQL — baca dari view v_ledger_b
# ============================================================
class _PGBridge:
    """Shim BaseGateway.request() → view transaksi.v_ledger_b.

    [REFACTOR-OPSI-B] SELECT menyertakan seluruh field `__*` dari view
    (proyeksi `batch_summary`). Mapping data dict mengekspos key `__*`
    agar `InvoiceService.business_rows()` menjadi query murni.

    [FIX-TERMIN-OVERRIDE] `__termin_hari` (agen menang atas batch)
    tetap disediakan untuk `resolve_cycle` legacy.

    [FIX-A3-JATUH-TEMPO] `JATUH TEMPO` = `jatuh_tempo_computed`
    (`tanggal_mulai + termin_hari`). `CATATAN JATUH TEMPO` (tanggal
    terbit invoice) tetap sebagai field terpisah.
    """

    name = "pg_bridge_b"
    _SUPPORTED = frozenset({
        "LIST_SHEETS", "HEADERS", "READ", "READ_MANY", "UPDATE_ROW",
    })
    _CANONICAL_HEADERS = (
        "TANGGAL", "AGEN", "KRISTAL", "SERUT", "HARGA", "JUMLAH",
        "JATUH TEMPO", "CATATAN JATUH TEMPO", "PIUTANG PER INVOICE",
        "PEMBAYARAN", "PIUTANG BERJALAN", "AMBIL/KIRIM",
        "Komisi", "Komisi Nominal", "Saldo Komisi", "Komisi Cair",
    )

    _UPDATE_COLUMN_MAP = {
        "PEMBAYARAN":           "pembayaran",
        "KOMISI CAIR":          "kredit",
        "JATUH TEMPO":          "jatuh_tempo",
        "PENERBITAN INVOICE":   "status_invoice",
        "CATATAN JATUH TEMPO":  "jatuh_tempo",
        "PIUTANG BERJALAN":     "piutang_berjalan",
        "STATUS INVOICE":       "status_invoice",
        "KOMISI NOMINAL":       "debit",
        "SALDO KOMISI":         "saldo",
        "KOMISI":               "komisi",
        "AGEN":                 "nama_customer",
        "KRISTAL":              "kristal",
        "SERUT":                "serut",
        "HARGA":                "harga",
        "JUMLAH":               "jumlah",
        "AMBIL/KIRIM":          "pengiriman",
    }

    def __init__(self, engine=None):
        self._engine = engine or pg_engine

    def supports(self, op: str) -> bool:
        return str(op or "").strip().upper() in self._SUPPORTED

    def health(self) -> dict:
        return {"status": "ok", "backend": "postgres", "source": "B"}

    def get_stats(self) -> dict:
        return {}

    def is_open(self) -> bool:
        return False

    def circuit_state(self) -> str:
        return "closed"

    def request(self, operation: str, entity: str = "", *,
                source=None, spreadsheet_id=None, worksheet=None,
                request_id=None, is_logging=False, **kwargs):
        op = str(operation or "").strip().upper()
        if op not in self._SUPPORTED:
            raise GatewayError(f"PG-Bridge B tidak mendukung operasi {op}.")
        ws = str(worksheet or entity or "").strip()

        if op == "LIST_SHEETS":
            return self._list_sheets()
        if op == "HEADERS":
            return list(self._CANONICAL_HEADERS)
        if op == "READ":
            return self._read(ws, kwargs.get("filters"))
        if op == "READ_MANY":
            return self._read_many(
                kwargs.get("worksheets") or [], kwargs.get("filters")
            )
        if op == "UPDATE_ROW":
            return self._update_row(
                ws, kwargs.get("row_number"), kwargs.get("data") or {}
            )
        raise GatewayError(f"PG-Bridge B tidak mendukung {op}.")

    def _list_sheets(self) -> list[str]:
        with self._engine.connect() as c:
            rows = c.execute(text(
                "SELECT DISTINCT nama_agen FROM transaksi.v_ledger_b "
                "WHERE nama_agen IS NOT NULL AND nama_agen <> '' "
                "ORDER BY nama_agen"
            )).fetchall()
        return [str(r[0]) for r in rows]

    def _read(self, sheet: str, filters) -> list[dict]:
        """[REFACTOR-OPSI-B] Baca seluruh field __* dari view.

        Field `__*` sudah dimaterialisasi oleh `DeriveWorker` ke
        `transaksi.batch_summary` dan diproyeksikan oleh `v_ledger_b`.
        Tidak ada hitung ulang FIFO/status/no_inv di adapter.
        """
        if not sheet:
            raise GatewayError("worksheet wajib untuk READ.")

        self._maybe_auto_derive_agen(sheet)

        with self._engine.connect() as c:
            rows = c.execute(text("""
                SELECT master_id,
                       tanggal,
                       nama_customer,
                       kristal, serut, harga, jumlah,
                       total_invoice,
                       catatan_jatuh_tempo_raw,
                       jatuh_tempo_computed,
                       piutang_per_invoice,
                       pembayaran,
                       piutang_berjalan,
                       pengiriman,
                       komisi_nominal,
                       saldo_komisi,
                       komisi_cair,
                       agen_termin_hari,
                       agen_duedate,
                       termin_hari       AS batch_termin_hari,
                       batch_id,

                       -- [REFACTOR-OPSI-B] Field materialisasi view
                       __tanggal_awal,
                       __tanggal_akhir,
                       __transaction_count,
                       __batch_index,
                       __no_inv,
                       __total_invoice,
                       __total_pembayaran,
                       __amount_paid,
                       __outstanding,
                       __running_balance,
                       __next_invoice_exists,
                       __jatuh_tempo,
                       __is_unpaid,
                       __is_overpaid,
                       __fifo_source,
                       __raw_source_marks_lunas,
                       __nama_customer,
                       __sub_agen
                  FROM transaksi.v_ledger_b
                 WHERE LOWER(nama_agen) = LOWER(:agen)
                 ORDER BY master_id
            """), {"agen": sheet}).fetchall()

        out: list[dict] = []
        for r in rows:
            m = dict(r._mapping)

            # [FIX-TERMIN-OVERRIDE] Termin efektif: agen menang atas batch.
            effective_termin = (
                m.get("agen_termin_hari")
                if m.get("agen_termin_hari") is not None
                else m.get("batch_termin_hari")
            )

            out.append({
                "TANGGAL":              m["tanggal"],
                "AGEN":                 m["nama_customer"],
                "KRISTAL":              m["kristal"],
                "SERUT":                m["serut"],
                "HARGA":                m["harga"],
                "JUMLAH":               m["jumlah"],
                # [FIX-A3-JATUH-TEMPO] `JATUH TEMPO` = computed A.4.
                "JATUH TEMPO":          m["jatuh_tempo_computed"],
                # Raw CATATAN (tanggal terbit invoice) — field terpisah.
                "CATATAN JATUH TEMPO":  m["catatan_jatuh_tempo_raw"],
                "PIUTANG PER INVOICE":  m["piutang_per_invoice"],
                "TOTAL_INVOICE_RAW":    m["total_invoice"],
                "PEMBAYARAN":           m["pembayaran"],
                "PIUTANG BERJALAN":     m["piutang_berjalan"],
                "AMBIL/KIRIM":          m["pengiriman"],
                "Komisi Nominal":       m["komisi_nominal"],
                "Saldo Komisi":         m["saldo_komisi"],
                "Komisi Cair":          m["komisi_cair"],

                # Internal legacy
                "__row_id":             int(m["master_id"]),
                "__termin_hari":        (
                    int(effective_termin)
                    if effective_termin is not None else None
                ),
                "__agen_duedate":       (
                    int(m["agen_duedate"])
                    if m.get("agen_duedate") is not None else None
                ),
                "__batch_id":           m.get("batch_id"),

                # [REFACTOR-OPSI-B] Batch-level fields (proyeksi view)
                "__tanggal_awal":       m.get("__tanggal_awal"),
                "__tanggal_akhir":      m.get("__tanggal_akhir"),
                "__transaction_count":  m.get("__transaction_count"),
                "__batch_index":        m.get("__batch_index"),
                "__no_inv":             m.get("__no_inv"),
                "__total_invoice":      m.get("__total_invoice"),
                "__total_pembayaran":   m.get("__total_pembayaran"),
                "__amount_paid":        m.get("__amount_paid"),
                "__outstanding":        m.get("__outstanding"),
                "__running_balance":    m.get("__running_balance"),
                "__next_invoice_exists": m.get("__next_invoice_exists"),
                "__jatuh_tempo":        m.get("__jatuh_tempo"),
                "__is_unpaid":          m.get("__is_unpaid"),
                "__is_overpaid":        m.get("__is_overpaid"),
                "__fifo_source":        m.get("__fifo_source"),
                "__raw_source_marks_lunas": m.get("__raw_source_marks_lunas"),
                "__nama_customer":      m.get("__nama_customer"),
                "__sub_agen":           m.get("__sub_agen"),
            })
        return out

    def _read_many(self, worksheets, filters) -> dict:
        rows_by_sheet: dict[str, list[dict]] = {}
        for ws in worksheets:
            try:
                rows_by_sheet[str(ws)] = self._read(str(ws), filters)
            except Exception as exc:
                log.warning("READ_MANY %s gagal: %s", ws, exc)
                rows_by_sheet[str(ws)] = []
        return {
            "rows_by_sheet": rows_by_sheet,
            "processed": len(rows_by_sheet),
            "truncated": False,
        }

    # ------------------------------------------------------------------
    # [FIX-TERMIN-DRIFT] Auto-re-derivasi saat termin_hari agen drift.
    # ------------------------------------------------------------------
    def _maybe_auto_derive_agen(self, agen: str) -> None:
        """[FIX-TERMIN-DRIFT] Auto-re-derivasi saat drift termin terdeteksi.

        Return None. Fail-soft: kegagalan tidak menaikkan exception
        ke caller (laporan tetap dilayani dari state lama).
        """
        agen_str = str(agen or "").strip()
        if not agen_str:
            return

        try:
            with self._engine.connect() as c:
                row = c.execute(text("""
                    SELECT a.termin_hari           AS agen_term,
                           MIN(b.termin_hari)      AS batch_term
                      FROM transaksi.agen a
                      LEFT JOIN transaksi.batch b
                             ON LOWER(b.nama_agen) = LOWER(a.nama_agen)
                     WHERE LOWER(a.nama_agen) = LOWER(:agen)
                     GROUP BY a.termin_hari
                     LIMIT 1
                """), {"agen": agen_str}).fetchone()
        except Exception as exc:
            log.warning(
                "[FIX-TERMIN-DRIFT] gagal cek drift termin agen=%s: %s",
                agen_str, exc,
            )
            return

        if row is None:
            return
        agen_term = row.agen_term
        batch_term = row.batch_term
        if agen_term is None or batch_term is None:
            return
        try:
            if int(agen_term) == int(batch_term):
                return
        except (TypeError, ValueError):
            return

        now = time.monotonic()
        with _DERIVE_COOLDOWN_LOCK:
            last = _DERIVE_COOLDOWN.get(agen_str, 0.0)
            if now - last < _DERIVE_COOLDOWN_SECONDS:
                log.debug(
                    "[FIX-TERMIN-DRIFT] cooldown aktif agen=%s (%.1fs)",
                    agen_str, now - last,
                )
                return
            _DERIVE_COOLDOWN[agen_str] = now

        log.info(
            "[FIX-TERMIN-DRIFT] agen=%s agen_term=%s batch_term=%s "
            "→ memicu derive_agen(force=True).",
            agen_str, agen_term, batch_term,
        )
        try:
            from src.services.derive_worker import DeriveWorker
            DeriveWorker(self._engine).derive_agen(agen_str, force=True)
            log.info(
                "[FIX-TERMIN-DRIFT] derive_agen(agen=%s) selesai.",
                agen_str,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "[FIX-TERMIN-DRIFT] derive_agen agen=%s gagal: %s",
                agen_str, exc,
            )

    def _update_row(self, sheet: str, row_number, data: dict) -> dict:
        try:
            rid = int(row_number)
        except (TypeError, ValueError):
            raise GatewayError(f"row_number tidak valid: {row_number!r}")
        if rid < 1:
            raise GatewayError(f"row_number harus >= 1, dapat: {rid}")
        if not isinstance(data, dict) or not data:
            return {"ok": True, "updated": 0}
        
        update: dict[str, Any] = {}
        for k, v in data.items():
            col = self._UPDATE_COLUMN_MAP.get(norm(k))
            if col:
                update[col] = v
        if not update:
            return {"ok": True, "updated": 0}

        set_clause = ", ".join(f'"{c}" = :{c}' for c in update)
        if "pembayaran" in update:
            set_clause += ", _sync_origin = 'PG_PAYMENT_PENDING'"
        params: dict[str, Any] = dict(update)
        params["_rid"] = rid

        with self._engine.begin() as conn:
            res = conn.execute(text(
                f'UPDATE transaksi.staging_master '
                f'SET {set_clause} WHERE master_id = :_rid'
            ), params)
            if (res.rowcount or 0) == 0:
                raise GatewayError(
                    f"Record {sheet}:{rid} tidak ditemukan di "
                    f"transaksi.staging_master."
                )

        try:
            from src.services.derive_worker import DeriveWorker
            DeriveWorker(self._engine).derive_agen(sheet)
        except Exception as exc:
            log.warning(
                "derive_agen(%s) pasca UPDATE_ROW gagal: %s", sheet, exc,
            )

        return {"ok": True, "updated": len(update)}


def write_row(client, sheet_name: str, row_number: int,
              fields: dict[str, Any]):
    bridge = client if isinstance(client, _PGBridge) else _PGBridge()
    return bridge.request(
        "UPDATE_ROW", sheet_name, source="B",
        worksheet=sheet_name, row_number=int(row_number), data=fields,
    )


def require_header(client, sheet_name: str, target: str) -> str:
    bridge = client if isinstance(client, _PGBridge) else _PGBridge()
    target_norm = norm(target)
    headers = bridge.request(
        "HEADERS", sheet_name, source="B", worksheet=sheet_name
    ) or []
    for header in headers:
        if norm(header) == target_norm:
            return header
    raise ValueError(f"Sheet {sheet_name} tidak memiliki kolom {target}.")


@dataclass(frozen=True)
class LedgerRow:
    sheet: str
    row_number: int
    data: dict[str, Any]

    @property
    def record_id(self) -> str:
        return f"{self.sheet}:{self.row_number}"

    @property
    def agent(self) -> str:
        return self.sheet

    @property
    def sub_agent(self) -> str:
        return exact_text(pick(self.data, "agent", ""))


class BSheetDiscovery:
    def __init__(self, client=None):
        self.client = client if isinstance(client, _PGBridge) else _PGBridge()
        self._sheets: list[str] | None = None

    def sheets(self) -> list[str]:
        if self._sheets is None:
            result = self.client.request("LIST_SHEETS", "", source="B") or []
            self._sheets = [str(x) for x in result if str(x).strip()]
        return self._sheets

    def validate_agent(self, sheet_name: str) -> str:
        value = str(sheet_name or "").strip()
        if not value:
            raise ValueError("Nama sheet/agen Spreadsheet B wajib diisi.")
        available = self.sheets()
        if value not in available:
            raise ValueError(
                f"Sheet Spreadsheet B tidak ditemukan: {value}"
            )
        return value

    validate_customer_sheet = validate_agent

    def resolve_agent(self, agent_name: str) -> str:
        return self.validate_agent(agent_name)

    def discover_sub_agents(self, sheet_name: str) -> tuple[str, ...]:
        sheet = str(sheet_name or "").strip()
        if not sheet:
            return ()
        rows = BCustomerLedger(sheet, self.client, self).rows()
        seen: list[str] = []
        for row in rows:
            value = exact_text(pick(row.data, "agent", ""))
            if not value:
                continue
            if value not in seen:
                seen.append(value)
        return tuple(seen)

    @staticmethod
    def sub_agents(sheet_name: str) -> tuple[str, ...]:
        if sheet_name == "CIPONDOH GROUP":
            return CIPONDOH_SUB_AGENTS
        return ()


class BCustomerLedger:
    def __init__(self, sheet_name: str, client=None, discovery=None):
        self.sheet_name = str(sheet_name or "").strip()
        self.client = client if isinstance(client, _PGBridge) else _PGBridge()
        self.discovery = discovery or BSheetDiscovery(self.client)
        self.discovery.validate_agent(self.sheet_name)

    def headers(self):
        return self.client.request(
            "HEADERS", self.sheet_name, source="B",
            worksheet=self.sheet_name,
        ) or []

    def rows(self) -> list[LedgerRow]:
        values = self.client.request(
            "READ", self.sheet_name, source="B",
            worksheet=self.sheet_name,
        ) or []
        out: list[LedgerRow] = []
        for r in values:
            if not isinstance(r, dict):
                continue
            data = dict(r)
            rid = data.pop("__row_id", None)
            if rid is None:
                continue
            out.append(LedgerRow(self.sheet_name, int(rid), data))
        return out

    def filter_sub_agent(self, sub_agent: str) -> list[LedgerRow]:
        target = exact_text(sub_agent)
        return [row for row in self.rows() if row.sub_agent == target]

    def get_by_record_id(self, record_id: str) -> LedgerRow:
        sheet, row_number = BInvoiceLedgerAdapter.parse_record_id(record_id)
        if sheet != self.sheet_name:
            raise ValueError(
                f"Record {record_id} bukan milik sheet {self.sheet_name}."
            )
        for row in self.rows():
            if row.row_number == row_number:
                return row
        raise KeyError(f"Record {record_id} tidak ditemukan.")


class BInvoiceLedgerAdapter:
    def __init__(self, client=None, batch_size: int | None = None,
                 discovery: BSheetDiscovery | None = None):
        self.client = client if isinstance(client, _PGBridge) else _PGBridge()
        self.discovery = discovery or BSheetDiscovery(self.client)
        self.batch_size = batch_size or settings.invoice_batch_size
        if self.batch_size <= 0:
            raise ValueError("invoice batch size harus > 0")

    def list_sheets(self) -> list[str]:
        return self.discovery.sheets()

    @staticmethod
    def parse_record_id(record_id: str) -> tuple[str, int]:
        value = str(record_id or "").strip()
        if ":" not in value:
            raise ValueError(
                "ID record Spreadsheet B harus NAMA_SHEET:ROW_NUMBER."
            )
        sheet, row = value.rsplit(":", 1)
        if not sheet.strip() or not row.isdigit() or int(row) < 1:
            raise ValueError(f"ID record tidak valid: {value}")
        return sheet, int(row)

    @staticmethod
    def make_record_id(sheet_name: str, row_number: int) -> str:
        if not sheet_name or int(row_number) < 1:
            raise ValueError("sheet_name dan row_number tidak valid.")
        return f"{sheet_name}:{int(row_number)}"

    @staticmethod
    def _resolve_col_name(
        sample: dict[str, Any],
        candidates: tuple[str, ...],
    ) -> str | None:
        if not isinstance(sample, dict) or not sample:
            return None
        for c in candidates:
            if c in sample:
                return c
        upper_map = {
            str(k).strip().upper(): k
            for k in sample.keys()
            if k is not None
        }
        for c in candidates:
            key = str(c).strip().upper()
            if key in upper_map:
                return upper_map[key]
        return None

    def detect_cycle_from_rows(
        self,
        rows: list[LedgerRow],
    ) -> tuple[int, str, dict[str, int]]:
        if not rows:
            return self.batch_size, "fallback-empty", {}

        from src.services.invoice_service import (
            MIN_CYCLE as _CYCLE_MIN,
            detect_cycle_from_h as _detect_cycle_from_h,
        )
        from src.services.validation import is_date as _is_date

        sample = rows[0].data

        _DUE_NOTE_CANDIDATES: tuple[str, ...] = (
            "CATATAN JATUH TEMPO",
            "CATATAN JATUH",
            "DUE DATE",
            "TANGGAL JATUH TEMPO",
            "JATUH TEMPO",
        )

        col_h: str | None = None
        for candidate in _DUE_NOTE_CANDIDATES:
            if candidate not in sample:
                continue
            n_valid = 0
            for r in rows:
                v = r.data.get(candidate)
                if v is None or str(v).strip() == "":
                    continue
                if _is_date(v):
                    n_valid += 1
                    if n_valid >= 2:
                        break
            if n_valid >= 2:
                col_h = candidate
                break

        if col_h is None:
            col_h = self._resolve_col_name(sample, HEADER_ALIASES["due_note"])

        col_a = self._resolve_col_name(sample, HEADER_ALIASES["date"])
        col_g = self._resolve_col_name(
            sample, HEADER_ALIASES["invoice_marker"]
        )

        row_dicts = [r.data for r in rows]
        try:
            cycle, source, detail = _detect_cycle_from_h(
                row_dicts, col_h, col_a, col_g,
                min_cycle=_CYCLE_MIN, fallback=self.batch_size,
            )
        except Exception:
            return self.batch_size, "fallback-error", {}

        if not cycle or cycle <= 0:
            return self.batch_size, "fallback-invalid", detail or {}
        return cycle, source, detail or {}

    def resolve_cycle(self, rows: list[LedgerRow]) -> tuple[int, str]:
        """Tentukan panjang cycle batching untuk sekumpulan LedgerRow.

        Prioritas:
          1. `__termin_hari` dari ledger (dari `transaksi.agen.termin_hari`,
             fallback `transaksi.batch.termin_hari`) — nilai yang
             DIKONFIGURASI user/admin.
          2. Auto-deteksi dari gap tanggal (`detect_cycle_from_rows`) —
             legacy fallback untuk data tanpa termin tersimpan.
          3. `self.batch_size` — default terakhir.

        [REFACTOR-OPSI-B] Dipertahankan untuk batches_from_rows legacy
        (Invoice Gate `post_invoice`, `get_invoice`). `business_rows()`
        refactor TIDAK memakai ini — langsung group by `__batch_id`.
        """
        if not rows:
            return self.batch_size, "fallback-empty"

        # 1) Nilai termin dari DB (agen menang atas batch).
        for row in rows:
            termin = row.data.get("__termin_hari")
            if termin is None:
                continue
            try:
                v = int(termin)
            except (TypeError, ValueError):
                continue
            if v > 0:
                return v, "db-termin_hari"

        # 2) Auto-deteksi dari gap tanggal (data historis tanpa termin).
        try:
            cycle, source, _detail = self.detect_cycle_from_rows(rows)
        except Exception:
            return self.batch_size, "fallback-error"
        if not cycle or cycle <= 0:
            return self.batch_size, "fallback-invalid"
        return cycle, source

    def rows(self, sheet_name: str, *,
             sub_agent: str | None = None) -> list[LedgerRow]:
        rows = BCustomerLedger(
            sheet_name, self.client, self.discovery
        ).rows()
        if sub_agent is not None:
            target = exact_text(sub_agent)
            rows = [r for r in rows if r.sub_agent == target]
        return rows

    def batches(self, sheet_name: str, *, sub_agent: str | None = None):
        rows = self.rows(sheet_name, sub_agent=sub_agent)
        return self.batches_from_rows(rows)

    @staticmethod
    def _is_running_zero(row: LedgerRow) -> bool:
        """True bila baris adalah penutup siklus (PIUTANG BERJALAN = 0)."""
        raw = pick(row.data, "running_receivable", None)
        if raw is None or str(raw).strip() == "":
            return False
        return abs(dec(raw)) < Decimal("0.001")

    def batches_from_rows(self, rows, *, cycle: int | None = None):
        """[LEGACY] Chunking count-based untuk Invoice Gate.

        [REFACTOR-OPSI-B] `business_rows()` TIDAK memakai ini — langsung
        group by `__batch_id`. Dipertahankan untuk `post_invoice`
        (yang butuh `invoice_eligible`, `end_row`, dsb.).
        """
        rows = list(rows)
        groups: dict[str, list[LedgerRow]] = {}
        order: list[str] = []
        for row in rows:
            key = exact_text(pick(row.data, "agent", ""))
            if not key:
                continue
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(row)

        out = []
        for key in order:
            sub_rows = groups[key]
            if cycle is not None:
                sub_cycle = cycle
            else:
                sub_cycle, _source = self.resolve_cycle(sub_rows)
            if not sub_cycle or sub_cycle <= 0:
                sub_cycle = self.batch_size

            current: list[LedgerRow] = []
            for row in sub_rows:
                current.append(row)

                # [FIX-REQUEST01-GRAHA]
                # PIUTANG BERJALAN = 0 menutup batch (sinkron dengan
                # business_rows legacy).
                boundary = self._is_running_zero(row)

                if len(current) == sub_cycle or boundary:
                    out.append(self._batch(current, key, sub_cycle))
                    current = []
            if current:
                out.append(self._batch(current, key, sub_cycle))
        return out

    def all_rows(self, *,
                 time_budget_ms: int | None = None
                 ) -> dict[str, list[LedgerRow]]:
        names = self.list_sheets()
        out: dict[str, list[LedgerRow]] = {}
        for sheet in names:
            out[sheet] = BCustomerLedger(
                sheet, self.client, self.discovery
            ).rows()
        self._last_read_meta = {
            "processed": len(out),
            "total": len(names),
            "truncated": False,
        }
        return out

    def all_batches(self, *, sub_agent: str | None = None,
                    time_budget_ms: int | None = None):
        rows_by_sheet = self.all_rows(time_budget_ms=time_budget_ms)
        target = exact_text(sub_agent) if sub_agent is not None else None
        out = []
        for rows in rows_by_sheet.values():
            if target is not None:
                rows = [r for r in rows if r.sub_agent == target]
            out.extend(self.batches_from_rows(rows))
        meta = getattr(self, "_last_read_meta", {}) or {}
        return out, {
            "processed": meta.get("processed"),
            "total": meta.get("total"),
            "truncated": bool(meta.get("truncated")),
        }

    def update_row(self, sheet_name: str, row_number: int,
                   fields: dict[str, Any]):
        return write_row(self.client, sheet_name, row_number, fields)

    def _batch(self, rows, sub_agent: str, cycle: int | None = None):
        """[LEGACY] Bangun dict batch per (sheet, sub_agent).

        Dipakai oleh Invoice Gate (`post_invoice`, `get_invoice`).
        `business_rows()` refactor TIDAK memakai ini.

        [FIX-A3-JATUH-TEMPO] `due_date` = computed A.4; `due_note` =
        raw CATATAN JATUH TEMPO untuk kompatibilitas konsumen lama.
        """
        rows = list(rows)
        if cycle is None:
            cycle = self.batch_size
        total = sum((row_total(r.data) for r in rows), Decimal("0"))
        payment = sum(
            (dec(pick(r.data, "payment")) for r in rows), Decimal("0")
        )
        last = rows[-1].data
        running = dec(pick(last, "running_receivable"))
        per_invoice = dec(pick(last, "invoice_receivable"))
        outstanding = running if running != 0 else per_invoice

        # [FIX-A3-JATUH-TEMPO] Computed A.4 dari `_PGBridge._read`.
        computed_due = str(last.get("JATUH TEMPO", "") or "").strip()
        raw_note = pick(last, "due_note", "")
        effective_due = computed_due or str(raw_note or "").strip()

        return {
            "source": "B",
            "sheet": rows[0].sheet,
            "agent": rows[0].sheet,
            "sub_agent": sub_agent,
            "invoice_dates": [pick(row.data, "date", "") for row in rows],
            "record_ids": [r.record_id for r in rows],
            "start_row": rows[0].row_number,
            "end_row": rows[-1].row_number,
            "transaction_count": len(rows),
            "invoice_batch_size": cycle,
            "invoice_eligible": len(rows) == cycle,
            "total": float(total),
            "invoice_marker": pick(last, "invoice_marker", ""),
            # Raw CATATAN JATUH TEMPO (tanggal terbit) — dipertahankan.
            "due_note": raw_note,
            # [FIX-A3-JATUH-TEMPO] Computed A.4 — sumber utama.
            "due_date": effective_due,
            "invoice_receivable": float(per_invoice),
            "running_receivable": float(running),
            "payment": float(payment),
            "outstanding": float(outstanding),
        }


class BPaymentLedgerAdapter:
    def __init__(self, client=None, discovery: BSheetDiscovery | None = None):
        self.client = client if isinstance(client, _PGBridge) else _PGBridge()
        self.discovery = discovery or BSheetDiscovery(self.client)

    def rows(self, sheet_name: str, *, sub_agent: str | None = None):
        ledger = BCustomerLedger(sheet_name, self.client, self.discovery)
        if sub_agent is not None:
            return ledger.filter_sub_agent(sub_agent)
        return ledger.rows()

    def payments(self, sheet_name: str, *, sub_agent: str | None = None):
        return [
            {
                "sheet": r.sheet,
                "agent": r.sheet,
                "sub_agent": r.sub_agent,
                "row_number": r.row_number,
                "record_id": r.record_id,
                "payment": float(dec(pick(r.data, "payment"))),
                "data": r.data,
            }
            for r in self.rows(sheet_name, sub_agent=sub_agent)
            if dec(pick(r.data, "payment")) != 0
        ]

    @staticmethod
    def parse_record_id(record_id: str) -> tuple[str, int]:
        return BInvoiceLedgerAdapter.parse_record_id(record_id)

    def get_row(self, sheet_name: str, record_id: str) -> LedgerRow:
        return BCustomerLedger(
            sheet_name, self.client, self.discovery
        ).get_by_record_id(record_id)

    def update_row(self, sheet_name: str, row_number: int,
                   fields: dict[str, Any]):
        return write_row(self.client, sheet_name, row_number, fields)

    def total(self, sheet_name: str, *, sub_agent: str | None = None):
        return float(sum(
            (dec(x["payment"]) for x in
             self.payments(sheet_name, sub_agent=sub_agent)),
            Decimal("0"),
        ))


class BCommissionLedgerAdapter:
    BASE = Decimal("750")
    AMBIL_THRESHOLD = Decimal("10500")
    KIRIM_THRESHOLD = Decimal("12000")

    def __init__(self, client=None, discovery: BSheetDiscovery | None = None):
        self.client = client if isinstance(client, _PGBridge) else _PGBridge()
        self.discovery = discovery or BSheetDiscovery(self.client)

    @classmethod
    def calculate_rate(cls, mode: str, price: Any) -> Decimal:
        p = dec(price)
        m = norm(mode)
        threshold = (
            cls.AMBIL_THRESHOLD if m == "AMBIL" else cls.KIRIM_THRESHOLD
        )
        return (
            cls.BASE if p >= threshold
            else cls.BASE - (threshold - p) / Decimal("2")
        )

    @classmethod
    def calculate_nominal(cls, mode, price, crystal, shaved):
        return cls.calculate_rate(mode, price) * (
            dec(crystal) + dec(shaved)
        )

    def calculate_row(self, row: dict[str, Any],
                      previous_balance: Any = 0):
        debit = dec(pick(row, "commission_amount"))
        if debit == 0:
            debit = self.calculate_nominal(
                pick(row, "delivery_mode", ""),
                pick(row, "price", 0),
                pick(row, "crystal", 0),
                pick(row, "shaved", 0),
            )
        paid = dec(pick(row, "commission_paid"))
        balance = dec(previous_balance) + debit - paid
        return {
            "rate": float(self.calculate_rate(
                pick(row, "delivery_mode", ""),
                pick(row, "price", 0),
            )),
            "nominal": float(debit),
            "paid": float(paid),
            "balance": float(balance),
        }

    def rows(self, sheet_name: str, *, sub_agent: str | None = None):
        ledger = BCustomerLedger(sheet_name, self.client, self.discovery)
        if sub_agent is not None:
            return ledger.filter_sub_agent(sub_agent)
        return ledger.rows()

    def calculate(self, sheet_name: str, *, sub_agent: str | None = None):
        balance = Decimal("0")
        out = []
        for r in self.rows(sheet_name, sub_agent=sub_agent):
            calc = self.calculate_row(r.data, balance)
            balance = Decimal(str(calc["balance"]))
            out.append({
                "sheet": r.sheet,
                "agent": r.sheet,
                "sub_agent": r.sub_agent,
                "row_number": r.row_number,
                "record_id": r.record_id,
                **calc,
                "data": r.data,
            })
        return out

    @staticmethod
    def parse_record_id(record_id: str) -> tuple[str, int]:
        return BInvoiceLedgerAdapter.parse_record_id(record_id)

    def get_row(self, sheet_name: str, record_id: str) -> LedgerRow:
        return BCustomerLedger(
            sheet_name, self.client, self.discovery
        ).get_by_record_id(record_id)

    def update_row(self, sheet_name: str, row_number: int,
                   fields: dict[str, Any]):
        return write_row(self.client, sheet_name, row_number, fields)


class BSalesLedgerAdapter(BPaymentLedgerAdapter):
    def transactions(self, sheet_name: str, *,
                     sub_agent: str | None = None):
        return [
            {
                "sheet": r.sheet,
                "agent": r.sheet,
                "sub_agent": r.sub_agent,
                "row_number": r.row_number,
                "record_id": r.record_id,
                "total": float(row_total(r.data)),
                "data": r.data,
            }
            for r in self.rows(sheet_name, sub_agent=sub_agent)
            if row_total(r.data) != 0
        ]


__all__ = [
    "AGENT_SHEETS", "CIPONDOH_SUB_AGENTS", "HEADER_ALIASES",
    "norm", "exact_text", "dec", "pick", "row_total",
    "write_row", "require_header", "LedgerRow",
    "BSheetDiscovery", "BCustomerLedger",
    "BInvoiceLedgerAdapter", "BPaymentLedgerAdapter",
    "BCommissionLedgerAdapter", "BSalesLedgerAdapter",
]