"""Derivasi downstream dari `transaksi.staging_master` (runtime, pure).

[FOKUS A — Pemisahan Entitas]
    Derivasi dipisah menjadi 5 fungsi yang mencerminkan 5 entitas
    fisik di schema `transaksi.*` (lihat scripts/db/003_transaksi_tables.sql):

        staging_master  →  derive_staging_rows()
        termin          →  derive_termin_records()
        agen            →  derive_agen_records()
        customer        →  derive_customer_records()
        batch           →  derive_batch_records()

    Setiap fungsi bersifat PURE (tidak menyentuh DB) dan mengembalikan
    struktur yang mirror kolom tabel tujuan. `build_ledger_rows`
    mengorkestrasi kelimanya untuk membangun baris kanonik B.

Prinsip:
    staging_master (per agen)  →  build_ledger_rows()  →  baris kanonik B

Aturan bisnis yang diimplementasikan (readme.aturan):
    A.1  sortir: nama_customer → nama_agen → tanggal
    A.2  termin per agen dari gab jatuh_tempo + boundary
    A.3  batch per (agen, customer), size = termin.hari
    A.4  jatuh_tempo = batch.tanggal_mulai + termin_hari
    A.6  kunci grouping = (nama_agen, nama_customer)
    A.7  jumlah_invoice = running sum per batch
    A.9  piutang berjalan per agen = Σ batch total − Σ pembayaran
    A.22 kredit per unit = f(pengiriman, harga)
    A.23 debit = komisi_per_unit × (kristal + serut)
    A.24–A.31  saldo komisi = Σ kredit − Σ debit per agen
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

log = logging.getLogger(__name__)


# ============================================================
# Konstanta
# ============================================================
STD_TERMIN: tuple[int, ...] = (3, 7, 10, 14, 15, 30, 45, 60, 90)
MIN_GAP = 1
MAX_GAP = 365
DEFAULT_TERMIN = 30

HARD_CAP_MULTIPLIER = 10

_CACHE_TTL = 30.0
_CACHE_MAX = 256

_NUM_STRIP_RE = re.compile(r"[^\d.,\-]")
_EXCEL_EPOCH = date(1899, 12, 30)
_EXCEL_SERIAL_MIN = 20000
_EXCEL_SERIAL_MAX = 80000
_DATE_FORMATS = (
    "%d-%m-%Y", "%d/%m/%Y",
    "%m/%d/%Y",
    "%Y-%m-%d", "%Y/%m/%d",
    "%d %B %Y", "%d %b %Y",
    "%d-%b-%Y", "%d.%m.%Y",
    "%Y-%m-%d %H:%M:%S",
    "%d/%m/%y", "%d-%m-%y",
    "%d.%m.%y",
    "%y-%m-%d",
)


# ============================================================
# Parser primitif (port dari downstream_data.py)
# ============================================================
def parse_number(raw: Any) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    text = _NUM_STRIP_RE.sub("", str(raw).strip())
    if not text or text == "-":
        return None
    has_dot = "." in text
    has_comma = "," in text
    if has_dot and has_comma:
        if text.rfind(".") < text.rfind(","):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif has_comma:
        parts = text.split(",")
        if len(parts) == 2 and 1 <= len(parts[1]) <= 2:
            text = parts[0] + "." + parts[1]
        else:
            text = text.replace(",", "")
    elif has_dot:
        parts = text.split(".")
        if not (len(parts) == 2 and 1 <= len(parts[1]) <= 2):
            text = text.replace(".", "")
    try:
        return float(text)
    except ValueError:
        return None


def parse_date_loose(raw: Any) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    text = str(raw).strip()
    if not text:
        return None
    try:
        n = float(text)
        if _EXCEL_SERIAL_MIN < n < _EXCEL_SERIAL_MAX:
            return _EXCEL_EPOCH + timedelta(days=int(n))
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _round_termin(hari: int) -> int:
    return min(STD_TERMIN, key=lambda x: abs(x - hari))


def _is_boundary_row(total_invoice: Any, status_invoice: Any) -> bool:
    if total_invoice is not None:
        s = str(total_invoice).strip()
        if s and s != "0":
            return True
    if status_invoice is not None:
        if "TERBITKAN INVOICE" in str(status_invoice).upper():
            return True
    return False


# ============================================================
# FOKUS A — Dataclass entitas turunan (mirror DDL transaksi.*)
# ============================================================
@dataclass(frozen=True)
class DerivedStagingRow:
    """Baris staging_master yang sudah dinormalisasi (in-memory)."""
    master_id: int
    tanggal: date | None
    nama_agen: str
    nama_customer: str
    kristal: float | None
    serut: float | None
    harga: float | None
    jumlah: float | None
    total_invoice_raw: str | None
    jatuh_tempo_raw: str | None
    status_invoice_raw: str | None
    pembayaran: float
    pengiriman: str | None
    komisi: str | None
    debit: float
    kredit: float
    saldo: str | None
    catatan: str | None
    raw: dict[str, Any]


@dataclass(frozen=True)
class DerivedTermin:
    """Mirror kolom `transaksi.termin`."""
    hari: int
    kode: str
    deskripsi: str


@dataclass(frozen=True)
class DerivedAgen:
    """Mirror kolom `transaksi.agen` (subset)."""
    nama_agen: str
    termin_hari: int
    termin_label: str
    duedate: int | None = None
    ignore_month_boundary: bool = False
    batching_mode: bool = False


@dataclass(frozen=True)
class DerivedCustomer:
    """Mirror kolom `transaksi.customer` (subset)."""
    nama_customer: str


@dataclass(frozen=True)
class DerivedBatch:
    batch_id: str
    nama_agen: str
    nama_customer: str
    termin_hari: int
    tanggal_mulai: date | None
    tanggal_selesai: date | None
    keterangan: str
    seq: int
    total: float
    rows: tuple[DerivedStagingRow, ...]


# ============================================================
# FOKUS A — 5 Fungsi derivasi (satu per entitas)
# ============================================================
def derive_staging_rows(
    staging_rows: list[dict[str, Any]],
) -> list[DerivedStagingRow]:
    out: list[DerivedStagingRow] = []
    for r in staging_rows or []:
        master_id = int(r.get("master_id") or 0)
        if master_id <= 0:
            continue
        out.append(DerivedStagingRow(
            master_id=master_id,
            tanggal=parse_date_loose(r.get("tanggal")),
            nama_agen=str(r.get("nama_agen") or "").strip(),
            nama_customer=str(r.get("nama_customer") or "").strip(),
            kristal=parse_number(r.get("kristal")),
            serut=parse_number(r.get("serut")),
            harga=parse_number(r.get("harga")),
            jumlah=parse_number(r.get("jumlah")),
            total_invoice_raw=r.get("total_invoice"),
            jatuh_tempo_raw=r.get("jatuh_tempo"),
            status_invoice_raw=r.get("status_invoice"),
            pembayaran=parse_number(r.get("pembayaran")) or 0.0,
            pengiriman=r.get("pengiriman"),
            komisi=r.get("komisi"),
            debit=parse_number(r.get("debit")) or 0.0,
            kredit=parse_number(r.get("kredit")) or 0.0,
            saldo=r.get("saldo"),
            catatan=r.get("catatan"),
            raw=r,
        ))
    return out


def derive_termin_records(
    staging_by_agen: dict[str, list[DerivedStagingRow]],
) -> list[DerivedTermin]:
    if not staging_by_agen:
        return []
    distinct_hari: set[int] = set()
    for agen, rows in staging_by_agen.items():
        hari = derive_termin_hari([r.raw for r in rows])
        distinct_hari.add(hari)
    return [
        DerivedTermin(
            hari=h,
            kode=f"NET{h}",
            deskripsi=f"Termin {h} hari",
        )
        for h in sorted(distinct_hari)
    ]


def derive_agen_records(
    staging_by_agen: dict[str, list[DerivedStagingRow]],
    *,
    ignore_month_boundary_map: dict[str, bool] | None = None,
) -> dict[str, DerivedAgen]:
    out: dict[str, DerivedAgen] = {}
    imb_map = dict(ignore_month_boundary_map or {})
    for agen, rows in staging_by_agen.items():
        if not agen:
            continue
        hari = derive_termin_hari([r.raw for r in rows])
        out[agen] = DerivedAgen(
            nama_agen=agen,
            termin_hari=hari,
            termin_label=f"{hari} hari",
            ignore_month_boundary=bool(imb_map.get(agen, False)),
        )
    return out


def derive_customer_records(
    staging_rows: list[DerivedStagingRow],
) -> dict[str, DerivedCustomer]:
    out: dict[str, DerivedCustomer] = {}
    for r in staging_rows:
        if not r.nama_customer:
            continue
        if r.nama_customer not in out:
            out[r.nama_customer] = DerivedCustomer(nama_customer=r.nama_customer)
    return out

def _normalize_jt(raw: Any) -> str | None:
    if raw is None or str(raw).strip() == "":
        return None
    d = parse_date_loose(raw)
    return d.isoformat() if d else None


# ============================================================
# [BATCH-BOUNDARY] Deteksi boundary siklus invoice.
# ============================================================
def _is_cycle_boundary(
    row: DerivedStagingRow,
    next_row: DerivedStagingRow | None = None,
) -> bool:
    ti_val = parse_number(row.total_invoice_raw)
    if ti_val is not None and ti_val > 0:
        return True

    if next_row is not None:
        cur_jt = _normalize_jt(row.jatuh_tempo_raw)
        next_jt = _normalize_jt(next_row.jatuh_tempo_raw)
        if (
            cur_jt is not None
            and next_jt is not None
            and cur_jt != next_jt
        ):
            return True

    return False


def _reset(value: Any) -> bool:
    try:
        return abs(float(value or 0.0)) <= 0.001
    except (TypeError, ValueError):
        return False
    
def _is_last_transaction_of_month(
    items: list[tuple[date, int, DerivedStagingRow]],
    idx: int,
) -> bool:
    if idx + 1 >= len(items):
        return True
    cur = items[idx][0]
    nxt = items[idx + 1][0]
    return (nxt.year, nxt.month) != (cur.year, cur.month)


def _is_last_batch_of_month(
    current: list[tuple[date, int, DerivedStagingRow]],
    remaining_items: list[tuple[date, int, DerivedStagingRow]],
    termin_hari_eff: int,
) -> bool:
    if not remaining_items:
        return True
    cur_key = (current[-1][0].year, current[-1][0].month)
    next_key = (remaining_items[0][0].year, remaining_items[0][0].month)
    if next_key != cur_key:
        return True
    same_month = [
        it for it in remaining_items
        if (it[0].year, it[0].month) == cur_key
    ]
    return len(same_month) < termin_hari_eff


def derive_batch_records(
    staging_by_agen: dict[str, list[DerivedStagingRow]],
    agen_records: dict[str, DerivedAgen],
) -> list[DerivedBatch]:
    if not staging_by_agen:
        return []

    out: list[DerivedBatch] = []
    seq = 0

    for agen in sorted(staging_by_agen.keys(), key=lambda s: s.casefold()):
        rows = staging_by_agen[agen]
        termin_hari = (
            agen_records[agen].termin_hari
            if agen in agen_records
            else DEFAULT_TERMIN
        )
        termin_hari_eff = max(int(termin_hari or DEFAULT_TERMIN), 1)

        ignore_month = (
            agen_records[agen].ignore_month_boundary
            if agen in agen_records
            else False
        )
        is_calendar = (
            agen_records[agen].batching_mode
            if agen in agen_records
            else False
        )

        per_cust: dict[str, list[tuple[date, int, DerivedStagingRow]]] = defaultdict(list)
        for r in rows:
            if r.tanggal is None:
                continue
            per_cust[r.nama_customer].append((r.tanggal, r.master_id, r))

        for cust in sorted(per_cust.keys(), key=lambda s: s.casefold()):
            items = per_cust[cust]
            items.sort(key=lambda x: (x[0], x[1]))
            chunks: list[list[tuple[date, int, DerivedStagingRow]]] = []
            current: list[tuple[date, int, DerivedStagingRow]] = []
            pb_customer = 0.0

            for idx, item in enumerate(items):
                _, _, row = item
                jumlah = float(row.jumlah or 0.0)
                pembayaran = float(row.pembayaran or 0.0)
                pb_customer = jumlah + pb_customer - pembayaran
                current.append(item)
                remaining = items[idx + 1:]

                if _reset(pb_customer):
                    chunks.append(current)
                    current = []
                    pb_customer = 0.0
                    continue

                if not ignore_month and _is_last_transaction_of_month(items, idx):
                    chunks.append(current)
                    current = []
                    pb_customer = 0.0
                    continue

                if is_calendar:
                    span_days = (item[0] - current[0][0]).days + 1
                    if span_days >= termin_hari_eff:
                        chunks.append(current)
                        current = []
                        pb_customer = 0.0
                else:
                    if len(current) >= termin_hari_eff:
                        if ignore_month or not _is_last_batch_of_month(
                            current, remaining, termin_hari_eff,
                        ):
                            chunks.append(current)
                            current = []
                            pb_customer = 0.0

            if current:
                chunks.append(current)

            for chunk in chunks:
                if not chunk:
                    continue
                seq += 1
                batch_id = f"{seq:04d}"
                _tm = chunk[0][0]
                _ts = chunk[-1][0]
                tanggal_mulai = _tm if _tm != date.min else None
                tanggal_selesai = _ts if _ts != date.min else None
                total = sum((r.jumlah or 0.0) for _, _, r in chunk)
                if tanggal_mulai is not None:
                    _range = (
                        f"{tanggal_mulai.strftime('%d-%m-%Y')} s/d "
                        f"{tanggal_selesai.strftime('%d-%m-%Y')}"
                    )
                else:
                    _range = "(tanggal tidak tersedia)"
                keterangan = (
                    f"Batch {batch_id} agen {agen} customer {cust or '-'} "
                    f"termin {termin_hari} hari, {_range}"
                )
                out.append(DerivedBatch(
                    batch_id=batch_id,
                    nama_agen=agen,
                    nama_customer=cust,
                    termin_hari=termin_hari,
                    tanggal_mulai=tanggal_mulai,
                    tanggal_selesai=tanggal_selesai,
                    keterangan=keterangan,
                    seq=seq,
                    total=total,
                    rows=tuple(r for _, _, r in chunk),
                ))
    return out


# ============================================================
# Termin derivation (A.2) — dipakai derive_termin_records/agen
# ============================================================
def derive_termin_hari(rows: list[dict[str, Any]]) -> int:
    """Termin hari per agen (kaskade, data-driven)."""
    per_cust: dict[str, set[date]] = defaultdict(set)
    for r in rows:
        jt = parse_date_loose(r.get("jatuh_tempo"))
        if jt is None:
            continue
        cust = str(r.get("nama_customer") or "").strip()
        per_cust[cust].add(jt)

    cust_modals: list[int] = []
    for dates_set in per_cust.values():
        dates = sorted(dates_set)
        if len(dates) < 2:
            continue
        gaps = [
            (dates[i + 1] - dates[i]).days
            for i in range(len(dates) - 1)
        ]
        gaps = [g for g in gaps if MIN_GAP <= g <= MAX_GAP]
        if not gaps:
            continue
        cust_modals.append(Counter(gaps).most_common(1)[0][0])
    if cust_modals:
        modal = Counter(cust_modals).most_common(1)[0][0]
        return _round_termin(modal)

    boundary_dates: list[date] = []
    for r in rows:
        if not _is_boundary_row(r.get("total_invoice"), r.get("status_invoice")):
            continue
        tgl = parse_date_loose(r.get("tanggal"))
        if tgl is not None:
            boundary_dates.append(tgl)
    uniq = sorted(set(boundary_dates))
    if len(uniq) >= 2:
        gaps = [(uniq[i + 1] - uniq[i]).days for i in range(len(uniq) - 1)]
        gaps = [g for g in gaps if MIN_GAP <= g <= MAX_GAP]
        if gaps:
            modal = Counter(gaps).most_common(1)[0][0]
            return _round_termin(modal)

    positions: list[int] = []
    for i, r in enumerate(rows, start=1):
        if _is_boundary_row(r.get("total_invoice"), r.get("status_invoice")):
            positions.append(i)
    if len(positions) >= 2:
        gaps = [positions[i + 1] - positions[i]
                for i in range(len(positions) - 1)]
        gaps = [g for g in gaps if MIN_GAP <= g <= MAX_GAP]
        if gaps:
            modal = Counter(gaps).most_common(1)[0][0]
            return _round_termin(modal)

    log.warning(
        "Agen %r: tidak ada marker boundary, default %d hari.",
        rows[0].get("nama_agen") if rows else "-", DEFAULT_TERMIN,
    )
    return DEFAULT_TERMIN


# ============================================================
# Agregat per agen (A.7, A.9, A.24–A.31)
# ============================================================
@dataclass(frozen=True)
class _AgenAggregates:
    batch_total_sum: float
    pembayaran_total: float
    komisi_debit_total: float
    komisi_kredit_total: float
    piutang_berjalan: float
    saldo_komisi: float


def compute_agen_aggregates_from_batches(
    rows: list[DerivedStagingRow],
    batches: list[DerivedBatch],
) -> _AgenAggregates:
    """Agregat per agen dari baris staging + batch records."""
    batch_total_sum = sum(b.total for b in batches)
    pembayaran_total = sum(r.pembayaran for r in rows)
    komisi_debit_total = sum(r.debit for r in rows)
    komisi_kredit_total = sum(r.kredit for r in rows)
    return _AgenAggregates(
        batch_total_sum=batch_total_sum,
        pembayaran_total=pembayaran_total,
        komisi_debit_total=komisi_debit_total,
        komisi_kredit_total=komisi_kredit_total,
        piutang_berjalan=batch_total_sum - pembayaran_total,
        saldo_komisi=komisi_kredit_total - komisi_debit_total,
    )


# ============================================================
# Row builder (bentuk kanonik B)
# ============================================================
def _compute_jatuh_tempo(
    batch: DerivedBatch, termin_hari: int,
) -> date | None:
    base = batch.tanggal_selesai or batch.tanggal_mulai
    if base is None:
        return None
    return base + timedelta(days=int(termin_hari))


def _build_row(
    *,
    staging: DerivedStagingRow,
    batch: DerivedBatch,
    running_sum: float,
    termin_hari: int,
    aggregates: _AgenAggregates,
) -> dict[str, Any]:
    jatuh_tempo = _compute_jatuh_tempo(batch, termin_hari)
    raw = staging.raw

    return {
        "TANGGAL": staging.tanggal,
        "AGEN": staging.nama_customer,
        "KRISTAL": staging.kristal,
        "SERUT": staging.serut,
        "HARGA": staging.harga,
        "JUMLAH": staging.jumlah,

        "JATUH TEMPO": jatuh_tempo.isoformat() if jatuh_tempo else None,
        "CATATAN JATUH TEMPO": staging.jatuh_tempo_raw,
        "STATUS INVOICE": staging.status_invoice_raw,

        "PIUTANG PER INVOICE": running_sum,

        "PEMBAYARAN": staging.pembayaran,

        "PIUTANG BERJALAN": aggregates.piutang_berjalan,

        "AMBIL/KIRIM": staging.pengiriman,

        "Komisi Nominal": aggregates.komisi_debit_total,
        "Saldo Komisi": aggregates.saldo_komisi,
        "Komisi Cair": aggregates.komisi_kredit_total,

        "__row_id": staging.master_id,
        "__batch_seq": batch.seq,
        "__batch_total": batch.total,
        "__termin_hari": termin_hari,
        "__batch_id": batch.batch_id,
    }


# ============================================================
# Orkestrator utama
# ============================================================
def build_ledger_rows(
    staging_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Ubah baris staging_master → baris kanonik B."""
    if not staging_rows:
        return []

    normalized = derive_staging_rows(staging_rows)
    if not normalized:
        return []

    staging_by_agen: dict[str, list[DerivedStagingRow]] = defaultdict(list)
    for r in normalized:
        staging_by_agen[r.nama_agen].append(r)

    for agen, rows in staging_by_agen.items():
        dropped = [
            (r.master_id, r.jumlah)
            for r in rows
            if r.tanggal is None and (r.jumlah or 0) != 0
        ]
        if dropped:
            total = sum(j for _, j in dropped if j is not None)
            log.warning(
                "Agen %r: %d baris ber-jumlah di-skip karena tanggal "
                "tidak valid (Σ jumlah = %.2f, master_id: %s)",
                agen, len(dropped), total,
                [m for m, _ in dropped[:5]],
            )

    termin_records = derive_termin_records(staging_by_agen)
    agen_records = derive_agen_records(staging_by_agen)
    customer_records = derive_customer_records(normalized)
    batch_records = derive_batch_records(staging_by_agen, agen_records)

    aggregates_per_agen: dict[str, _AgenAggregates] = {}
    for agen, rows in staging_by_agen.items():
        agen_batches = [b for b in batch_records if b.nama_agen == agen]
        aggregates_per_agen[agen] = compute_agen_aggregates_from_batches(
            rows, agen_batches,
        )

    batches_per_agen_cust: dict[tuple[str, str], list[DerivedBatch]] = defaultdict(list)
    for b in batch_records:
        batches_per_agen_cust[(b.nama_agen, b.nama_customer)].append(b)

    output: list[dict[str, Any]] = []
    for agen in sorted(staging_by_agen.keys(), key=lambda s: s.casefold()):
        agen_aggregates = aggregates_per_agen[agen]
        cust_keys = sorted(
            [k for k in batches_per_agen_cust if k[0] == agen],
            key=lambda k: k[1].casefold(),
        )
        for key in cust_keys:
            cust_batches = batches_per_agen_cust[key]
            cust_batches = sorted(
                cust_batches, key=lambda b: (b.tanggal_mulai, b.seq)
            )

            running = 0.0
            for batch in cust_batches:
                for staging_row in batch.rows:
                    running += staging_row.jumlah or 0.0
                    output.append(_build_row(
                        staging=staging_row,
                        batch=batch,
                        running_sum=running,
                        termin_hari=batch.termin_hari,
                        aggregates=agen_aggregates,
                    ))

    output.sort(key=lambda r: (
        str(r.get("AGEN") or "").casefold(),
        str(r.get("__row_id") or 0),
    ))
    return output


# ============================================================
# Caching (TTL + revision hash)
# ============================================================
_cache_lock = threading.Lock()
_cache: dict[str, tuple[float, str, list[dict[str, Any]]]] = {}


def _row_revision(rows: list[dict[str, Any]]) -> str:
    """Hash ringan untuk mendeteksi perubahan staging_master."""
    parts = []
    for r in rows:
        parts.append((
            r.get("master_id"),
            r.get("tanggal"),
            r.get("nama_customer"),
            r.get("kristal"),
            r.get("serut"),
            r.get("harga"),
            r.get("jumlah"),
            r.get("pembayaran"),
            r.get("debit"),
            r.get("kredit"),
            r.get("jatuh_tempo"),
            r.get("status_invoice"),
            r.get("total_invoice"),
        ))
    payload = json.dumps(parts, sort_keys=True, default=str).encode()
    return hashlib.sha256(payload).hexdigest()[:16]


def build_ledger_rows_cached(
    agen: str,
    staging_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Versi cache dari build_ledger_rows untuk satu agen."""
    agen_key = str(agen or "").strip()
    revision = _row_revision(staging_rows)
    now = time.monotonic()

    with _cache_lock:
        entry = _cache.get(agen_key)
        if entry is not None:
            stored_at, stored_rev, stored_rows = entry
            if stored_rev == revision and (now - stored_at) < _CACHE_TTL:
                return [dict(r) for r in stored_rows]

    result = build_ledger_rows(staging_rows)
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX:
            oldest = min(_cache.items(), key=lambda kv: kv[1][0])[0]
            _cache.pop(oldest, None)
        _cache[agen_key] = (time.monotonic(), revision, [dict(r) for r in result])
    return result


def invalidate_cache(agen: str | None = None) -> None:
    """Invalidasi cache derivasi. None = semua."""
    with _cache_lock:
        if agen is None:
            _cache.clear()
        else:
            _cache.pop(str(agen).strip(), None)


__all__ = [
    "STD_TERMIN", "DEFAULT_TERMIN",
    "parse_number", "parse_date_loose",
    "DerivedStagingRow", "DerivedTermin", "DerivedAgen",
    "DerivedCustomer", "DerivedBatch",
    "derive_staging_rows", "derive_termin_records",
    "derive_agen_records", "derive_customer_records",
    "derive_batch_records",
    "derive_termin_hari",
    "compute_agen_aggregates_from_batches",
    "build_ledger_rows", "build_ledger_rows_cached",
    "invalidate_cache",
]