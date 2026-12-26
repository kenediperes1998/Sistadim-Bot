# /home/nitesane98/Documents/Sistadim-ERP/scripts/db/downstream_data.py
"""
[DEPRECATED — [FIX-INTEGRASI-9]]
=================================
Skrip ini menargetkan tabel downstream lama:

    transaksi.penjualan, transaksi.invoice, transaksi.pembayaran,
    transaksi.komisi,   transaksi.piutang, transaksi.pendapatan.

Seluruh tabel tersebut sudah di-DROP CASCADE pada
`scripts/db/003_transaksi_tables.sql` (baris 24-30). Menjalankan skrip ini
sekarang akan menghasilkan `UndefinedTable`.

Gantinya gunakan:
    - Materialisasi turunan 5 entitas : `src/services/derive_worker.DeriveWorker`
    - Audit Sheets vs PG            : `scripts/db/audit_spreadsheet_vs_pg.py`
    - Sync dua arah                 : `scripts/db/sync_bidirectional.py`

Skrip dipertahankan HANYA sebagai dokumentasi historis; tidak ada perubahan
logika di body agar sesuai prinsip "jangan mengubah codebase di luar
cakupan perbaikan integrasi".
Populate master referensi (termin, batch, agen, customer) dan rebuild
6 tabel downstream berantai dari staging_master.

Alur mengikuti Skema_PostgreSQL_Transaksi_Database2.xlsx:

    staging_master  (TEXT — nilai spreadsheet apa adanya)
       │
       │  parsing di sini (parse_number / parse_date_loose)
       ▼
    termin, batch, agen, customer
       │
       ▼
    penjualan  (NUMERIC/DATE)
       ├─► invoice
       ├─► pembayaran
       ├─► komisi
       ├─► piutang
       └─► pendapatan

Perbaikan berdasarkan readme.aturan:
  - [A.7/A.9]  pembayaran.jumlah_invoice per agen = SUM dari
               MAX(invoice.jumlah_invoice) per batch (bukan SUM dari
               seluruh baris running sum). Tanpa perbaikan ini,
               pembayaran over-count dan piutang (yang di-copy dari
               pembayaran.sisa_tagihan) ikut salah.
  - [A.35/A.42] piutang menyimpan SEMUA agen, termasuk yang lunas
                (piutang_berjalan = 0) dan yang kelebihan bayar
                (piutang_berjalan < 0).
  - [A.18]      invoice.nomor_invoice = INV/<kode customer>/<nomor urut>,
                satu nomor per batch, berurutan per customer.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

# Bootstrap: pastikan project root ada di sys.path saat script dijalankan via path.
_THIS_FILE = Path(__file__).resolve()
_PROJECT_ROOT = _THIS_FILE.parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from sqlalchemy import text  # noqa: E402
from src.database.connection import pg_engine  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("downstream_data")

# Termin standar per xlsx (`readme.termin`).
STD_TERMIN: tuple[int, ...] = (3, 7, 14, 15, 30, 45, 60, 90)

# Batas gap valid saat analisis (hari).
MIN_GAP = 1
MAX_GAP = 365

# ============================================================
# PARSER — staging_master berisi TEXT mentah dari spreadsheet.
# ============================================================
_NUM_STRIP_RE = re.compile(r"[^\d.,\-]")
_EXCEL_EPOCH = date(1899, 12, 30)
_EXCEL_SERIAL_MIN = 20000
_EXCEL_SERIAL_MAX = 80000
_DATE_FORMATS = (
    "%d-%m-%Y", "%d/%m/%Y",
    "%Y-%m-%d", "%Y/%m/%d",
    "%d %B %Y", "%d %b %Y",
    "%d-%b-%Y", "%d.%m.%Y",
)


def parse_number(raw: Any) -> float | None:
    """Parse string berformat (Indonesia/US) → float."""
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
        if len(parts) == 2 and 1 <= len(parts[1]) <= 2:
            pass
        else:
            text = text.replace(".", "")

    try:
        return float(text)
    except ValueError:
        return None


def parse_date_loose(raw: Any) -> date | None:
    """Parse tanggal string → date."""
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
    """Deteksi baris boundary (awal siklus invoice).

    Boundary marker (data-driven):
      - `total_invoice` non-empty             → kolom I "PIUTANG PER INVOICE"
      - `status_invoice` ~ "TERBITKAN INVOICE" → kolom G "PENERBITAN INVOICE"
    """
    if total_invoice is not None:
        s = str(total_invoice).strip()
        if s and s != "0":
            return True
    if status_invoice is not None:
        if "TERBITKAN INVOICE" in str(status_invoice).upper():
            return True
    return False


# ============================================================
# FASE 1a — derive termin per agen
# ============================================================
def derive_agen_termin(conn) -> dict[str, int]:
    """Hitung `hari` termin per nama_agen (kaskade, data-driven).

    Urutan prioritas (semua berbasis data, bukan asumsi):
      1.  Primary    : gap `jatuh_tempo` per (agen, customer).
      2a. Fallback-1 : gap TANGGAL antar boundary per agen.
      2b. Fallback-2 : gap POSISI baris antar boundary per agen
                       (hanya bila tanggal boundary tidak lengkap).
      3.  Last resort: default 30 hari + WARNING eksplisit.
    """
    # ---------- 1) Primary: gap jatuh_tempo per (agen, customer) ----------
    rows = conn.execute(text("""
        SELECT nama_agen, nama_customer, jatuh_tempo
          FROM transaksi.staging_master
         WHERE jatuh_tempo IS NOT NULL
           AND jatuh_tempo <> ''
    """)).fetchall()

    per_agen_cust: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for agen, cust, jt_raw in rows:
        jt = parse_date_loose(jt_raw)
        if jt is None:
            continue
        per_agen_cust[agen][cust].add(jt)

    agen_termins: dict[str, int] = {}
    for agen, cust_map in per_agen_cust.items():
        cust_modals: list[int] = []
        for cust, jt_set in cust_map.items():
            dates = sorted(jt_set)
            if len(dates) < 2:
                continue
            gaps = [(dates[i + 1] - dates[i]).days
                    for i in range(len(dates) - 1)]
            gaps = [g for g in gaps if MIN_GAP <= g <= MAX_GAP]
            if not gaps:
                continue
            cust_modals.append(Counter(gaps).most_common(1)[0][0])

        if cust_modals:
            modal_agen = Counter(cust_modals).most_common(1)[0][0]
            agen_termins[agen] = _round_termin(modal_agen)

    # ---------- 2a) Fallback utama: gap TANGGAL antar boundary ----------
    bd_rows = conn.execute(text("""
        SELECT nama_agen, tanggal, total_invoice, status_invoice
          FROM transaksi.staging_master
         WHERE nama_agen IS NOT NULL
           AND nama_agen <> ''
         ORDER BY nama_agen, master_id
    """)).fetchall()

    agen_boundary_dates: dict[str, list[date]] = defaultdict(list)
    for r in bd_rows:
        if r.nama_agen in agen_termins:
            continue
        if not _is_boundary_row(r.total_invoice, r.status_invoice):
            continue
        tgl = parse_date_loose(r.tanggal)
        if tgl is None:
            continue
        agen_boundary_dates[r.nama_agen].append(tgl)

    for agen, dates in agen_boundary_dates.items():
        if agen in agen_termins:
            continue
        uniq = sorted(set(dates))
        if len(uniq) < 2:
            continue
        gaps = [(uniq[i + 1] - uniq[i]).days for i in range(len(uniq) - 1)]
        gaps = [g for g in gaps if MIN_GAP <= g <= MAX_GAP]
        if not gaps:
            continue
        modal = Counter(gaps).most_common(1)[0][0]
        agen_termins[agen] = _round_termin(modal)
        log.info(
            "  Agen %s: termin %d hari (fallback gap TANGGAL, marker=%d).",
            agen, agen_termins[agen], len(uniq),
        )

    # ---------- 2b) Fallback sekunder: gap POSISI antar boundary ----------
    inv_rows = conn.execute(text("""
        SELECT nama_agen,
               ROW_NUMBER() OVER (PARTITION BY nama_agen ORDER BY master_id) AS pos,
               total_invoice,
               status_invoice
          FROM transaksi.staging_master
         WHERE nama_agen IS NOT NULL
           AND nama_agen <> ''
    """)).fetchall()

    agen_boundary_pos: dict[str, set[int]] = defaultdict(set)
    for r in inv_rows:
        if r.nama_agen in agen_termins:
            continue
        if _is_boundary_row(r.total_invoice, r.status_invoice):
            agen_boundary_pos[r.nama_agen].add(int(r.pos))

    for agen, positions in agen_boundary_pos.items():
        if agen in agen_termins:
            continue
        ps = sorted(positions)
        if len(ps) < 2:
            continue
        gaps = [ps[i + 1] - ps[i] for i in range(len(ps) - 1)]
        gaps = [g for g in gaps if MIN_GAP <= g <= MAX_GAP]
        if not gaps:
            continue
        modal = Counter(gaps).most_common(1)[0][0]
        agen_termins[agen] = _round_termin(modal)
        log.warning(
            "  Agen %s: termin %d hari (fallback POSISI — kolom TANGGAL "
            "boundary tidak lengkap/valid, periksa sheet).",
            agen, agen_termins[agen],
        )

    # ---------- 3) Last resort: default 30 hari + WARNING eksplisit ----------
    all_agens = [r[0] for r in conn.execute(text("""
        SELECT DISTINCT nama_agen
          FROM transaksi.staging_master
         WHERE nama_agen IS NOT NULL
           AND nama_agen <> ''
    """)).fetchall()]

    for agen in all_agens:
        if agen in agen_termins:
            continue
        agen_termins[agen] = 30
        log.warning(
            "  Agen %r: tidak ada marker boundary apa pun di staging_master "
            "— default 30 hari. Perbaiki sheet atau override manual.",
            agen,
        )

    return agen_termins


# ============================================================
# FASE 1b — populate termin
# ============================================================
def populate_termin(conn, hari_set: set[int]) -> dict[int, int]:
    """Insert termins; return {hari: termin_id}. Idempotent via ON CONFLICT."""
    mapping: dict[int, int] = {}
    for hari in sorted(hari_set):
        kode = f"NET{hari}"
        deskripsi = f"Termin {hari} hari"
        row = conn.execute(text("""
            INSERT INTO transaksi.termin
                (kode, hari, deskripsi, create_by, create_at)
            VALUES (:k, :h, :d, 'system', now())
            ON CONFLICT (kode) DO UPDATE
                SET hari = EXCLUDED.hari,
                    deskripsi = EXCLUDED.deskripsi,
                    update_at = now()
            RETURNING termin_id
        """), {"k": kode, "h": hari, "d": deskripsi}).fetchone()
        mapping[hari] = int(row[0])
        log.info("  termin %s (hari=%d) → termin_id=%d", kode, hari, mapping[hari])
    return mapping


# ============================================================
# FASE 1c — populate batch (per agen+customer, size = termin.hari)
# ============================================================
def populate_batch(
    conn,
    agen_termins: dict[str, int],
) -> dict[int, str]:
    """Generate batch per (nama_agen, nama_customer), size = termin.hari.

    [A.3] Populate batch (per agen+customer, size = termin.hari).
    [A.6] Kunci grouping = (nama_agen, nama_customer).

    Urutan dalam tiap customer: tanggal, lalu master_id.
    """
    rows = conn.execute(text("""
        SELECT master_id, nama_agen, nama_customer, tanggal
          FROM transaksi.staging_master
         WHERE tanggal IS NOT NULL AND tanggal <> ''
           AND nama_agen IS NOT NULL AND nama_agen <> ''
    """)).fetchall()

    cust_rows: dict[tuple[str, str], list[tuple[date, int]]] = defaultdict(list)
    for r in rows:
        tgl = parse_date_loose(r.tanggal)
        if tgl is None:
            continue
        key = (r.nama_agen, r.nama_customer or "")
        cust_rows[key].append((tgl, r.master_id))

    master_to_batch: dict[int, str] = {}
    seq = 0
    for (agen, cust), items in cust_rows.items():
        termin_hari = agen_termins.get(agen)
        if termin_hari is None:
            log.error("BUG: agen %s tidak punya termin.", agen)
            continue

        items.sort(key=lambda x: (x[0], x[1]))

        for i in range(0, len(items), termin_hari):
            chunk = items[i:i + termin_hari]
            seq += 1
            batch_id = f"{seq:04d}"
            tgl_mulai = chunk[0][0]
            tgl_selesai = chunk[-1][0]
            keterangan = (
                f"Batch {batch_id} agen {agen} customer {cust} "
                f"termin {termin_hari} hari, "
                f"{tgl_mulai.strftime('%d-%m-%Y')} s/d "
                f"{tgl_selesai.strftime('%d-%m-%Y')}"
            )
            conn.execute(text("""
                INSERT INTO transaksi.batch
                    (batch_id, termin_hari, tanggal_mulai, tanggal_selesai,
                     keterangan, create_by, create_at)
                VALUES (:b, :th, :tm, :ts, :k, 'system', now())
            """), {
                "b": batch_id,
                "th": termin_hari,
                "tm": tgl_mulai,
                "ts": tgl_selesai,
                "k": keterangan,
            })
            for _, mid in chunk:
                master_to_batch[mid] = batch_id

    log.info(
        "  Total %d batch dibuat (per agen+customer, size termin.hari).",
        seq,
    )
    return master_to_batch


# ============================================================
# FASE 1d — populate agen
# ============================================================
def populate_agen(
    conn,
    agen_termins: dict[str, int],
    termin_map: dict[int, int],
) -> int:
    count = 0
    for agen, hari in agen_termins.items():
        termin_id = termin_map.get(hari)
        if termin_id is None:
            log.warning("  Skip agen %s: termin hari=%d tidak ada.", agen, hari)
            continue
        termin_str = f"{hari} hari"
        conn.execute(text("""
            INSERT INTO transaksi.agen
                (termin_id, nama_agen, termin, status, create_by, create_at)
            VALUES (:t, :n, :tt, 'AKTIF', 'system', now())
            ON CONFLICT (nama_agen) DO UPDATE
                SET termin_id = EXCLUDED.termin_id,
                    termin = EXCLUDED.termin,
                    update_at = now()
        """), {"t": termin_id, "n": agen, "tt": termin_str})
        count += 1
    log.info("  %d agen diproses.", count)
    return count


# ============================================================
# FASE 1e — populate customer
# ============================================================
def populate_customer(conn) -> int:
    row = conn.execute(text("""
        WITH ins AS (
            INSERT INTO transaksi.customer
                (nama_customer, status, create_by, create_at)
            SELECT DISTINCT nama_customer, 'AKTIF', 'system', now()
              FROM transaksi.staging_master
             WHERE nama_customer IS NOT NULL
               AND nama_customer <> ''
            RETURNING 1
        )
        SELECT count(*) FROM ins
    """)).fetchone()
    count = int(row[0]) if row else 0
    log.info("  %d customer diinsert.", count)
    return count


# ============================================================
# FASE 2 — rebuild penjualan
# ============================================================
def rebuild_penjualan(
    conn,
    master_to_batch: dict[int, str],
) -> int:
    """Insert penjualan diurutkan `nama_customer → nama_agen → tanggal`.

    [A.1] Sortir nama_customer → nama_agen → tanggal.
    [A.50] Pendapatan diakui saat penjualan (bukan saat invoice/pembayaran).
    Hanya baris dengan `jumlah ≠ 0` yang diproses.
    """
    rows = conn.execute(text("""
        SELECT master_id, tanggal, nama_agen, nama_customer,
               kristal, serut, harga, jumlah, pengiriman, catatan
          FROM transaksi.staging_master
    """)).fetchall()

    parsed: list[dict[str, Any]] = []
    skipped_jumlah = 0
    skipped_tanggal = 0
    skipped_batch = 0
    for r in rows:
        jumlah = parse_number(r.jumlah)
        if jumlah is None or jumlah == 0:
            skipped_jumlah += 1
            continue
        tgl = parse_date_loose(r.tanggal)
        if tgl is None:
            skipped_tanggal += 1
            continue
        batch_id = master_to_batch.get(r.master_id)
        if batch_id is None:
            skipped_batch += 1
            continue
        parsed.append({
            "mid": r.master_id,
            "bid": batch_id,
            "tgl": tgl,
            "ag": r.nama_agen,
            "cust": r.nama_customer,
            "kr": parse_number(r.kristal),
            "sr": parse_number(r.serut),
            "hr": parse_number(r.harga),
            "jm": jumlah,
            "pg": r.pengiriman,
            "ct": r.catatan or "",
            "_sort": (r.nama_customer or "", r.nama_agen or "", tgl, r.master_id),
        })

    # [A.1] Sortir customer → agen → tanggal
    parsed.sort(key=lambda x: x["_sort"])

    if parsed:
        conn.execute(text("""
            INSERT INTO transaksi.penjualan
                (master_id, batch_id, tanggal, nama_agen, nama_customer,
                 kristal, serut, harga, jumlah, pengiriman, catatan,
                 create_by, create_at)
            VALUES (:mid, :bid, :tgl, :ag, :cust,
                    :kr, :sr, :hr, :jm, :pg, :ct,
                    'system', now())
        """), [
            {k: v for k, v in p.items() if k != "_sort"} for p in parsed
        ])

    if skipped_jumlah:
        log.info("  Skip %d baris (jumlah kosong/0).", skipped_jumlah)
    if skipped_tanggal:
        log.info("  Skip %d baris (tanggal tidak valid).", skipped_tanggal)
    if skipped_batch:
        log.warning("  Skip %d baris (batch tidak ditemukan).", skipped_batch)

    row = conn.execute(text(
        "SELECT count(*) FROM transaksi.penjualan"
    )).fetchone()
    count = int(row[0]) if row else 0
    log.info("  penjualan: %d baris (sortir: customer → agen → tanggal).", count)
    return count


# ============================================================
# FASE 3a — rebuild invoice
# ============================================================
def rebuild_invoice(conn) -> int:
    """invoice 1:1 dengan penjualan, diurutkan per batch.

    [A-4]    jatuh_tempo = batch.tanggal_mulai + termin.hari
             → SERAGAM untuk seluruh baris dalam satu batch.
    [A-7]    jumlah_invoice = running sum per batch.
             Kolom `total` GENERATED ALWAYS AS (jumlah_invoice).
    [A-13]   invoice = total tagihan per siklus (bukan saldo piutang).
    [A-14]   invoice hanya berisi transaksi customer yang sama per siklus
             (dijamin karena batch dibuat per agen+customer).
    [A-18]   nomor_invoice = INV/<kode customer>/<nomor urut>.
             Satu nomor per batch (siklus), berurutan per customer.
    """
    # -------- Ambil tanggal_mulai + termin_hari per batch --------
    batch_meta: dict[str, dict] = {}
    for r in conn.execute(text("""
        SELECT b.batch_id, b.tanggal_mulai, b.termin_hari
          FROM transaksi.batch b
    """)).fetchall():
        batch_meta[r.batch_id] = {
            "tanggal_mulai": r.tanggal_mulai,
            "termin_hari":   r.termin_hari,
        }

    # -------- [A.18] Mapping customer → customer_id untuk nomor invoice --------
    cust_id_map: dict[str, int] = {
        r.nama_customer: int(r.customer_id)
        for r in conn.execute(text("""
            SELECT customer_id, nama_customer
              FROM transaksi.customer
             WHERE nama_customer IS NOT NULL
               AND nama_customer <> ''
        """)).fetchall()
    }

    # -------- Ambil baris invoice kandidat, TERURUT PER BATCH --------
    # Urutan (batch_id, tanggal, penjualan_id) mengunci running sum per
    # batch sehingga running sum selalu konsisten dengan urutan transaksi.
    rows = conn.execute(text("""
        SELECT
            p.penjualan_id, p.master_id, p.batch_id, p.tanggal,
            p.nama_agen, p.nama_customer,
            p.kristal, p.serut, p.harga, p.jumlah, p.catatan,
            sm.pembayaran AS pembayaran_raw
          FROM transaksi.penjualan p
          LEFT JOIN transaksi.staging_master sm ON sm.master_id = p.master_id
         ORDER BY p.batch_id, p.tanggal, p.penjualan_id
    """)).fetchall()

    # -------- [A.18] Generate nomor invoice berurutan per customer --------
    # Satu nomor per batch (batch = satu siklus customer pada agen).
    batch_customer: dict[str, str] = {}
    for r in rows:
        if r.batch_id not in batch_customer:
            batch_customer[r.batch_id] = r.nama_customer or ""

    cust_seq: dict[str, int] = defaultdict(int)
    batch_nomor: dict[str, str] = {}
    for bid, cust in batch_customer.items():
        cust_seq[cust] += 1
        kode = cust_id_map.get(cust, 0)
        batch_nomor[bid] = f"INV/{kode}/{cust_seq[cust]}"

    payload = []
    running_total: dict[str, float] = defaultdict(float)

    for r in rows:
        meta = batch_meta.get(r.batch_id, {})
        termin_hari = meta.get("termin_hari")
        tanggal_mulai = meta.get("tanggal_mulai")

        # [A.4] jatuh_tempo seragam per batch
        jatuh_tempo = None
        if tanggal_mulai is not None and termin_hari is not None:
            jatuh_tempo = tanggal_mulai + timedelta(days=termin_hari)

        # [A.7] running sum per batch → disimpan di jumlah_invoice
        running_total[r.batch_id] += float(r.jumlah or 0)

        payload.append({
            "mid":   r.master_id,
            "pid":   r.penjualan_id,
            "bid":   r.batch_id,
            "term":  termin_hari,
            "tgl":   r.tanggal,
            "ag":    r.nama_agen,
            "cust":  r.nama_customer,
            "kr":    r.kristal,
            "sr":    r.serut,
            "hr":    r.harga,
            "ji":    running_total[r.batch_id],   # [A.7] running sum
            "byr":   parse_number(r.pembayaran_raw),
            "jt":    jatuh_tempo,
            "no":    batch_nomor.get(r.batch_id),  # [A.18]
            "cat":   r.catatan,
        })

    if payload:
        conn.execute(text("""
            INSERT INTO transaksi.invoice
                (master_id, penjualan_id, batch_id, termin,
                 tanggal, nama_agen, nama_customer,
                 kristal, serut, harga, jumlah_invoice, pembayaran, jatuh_tempo,
                 nomor_invoice,
                 catatan, create_by, create_at)
            VALUES (:mid, :pid, :bid, :term,
                    :tgl, :ag, :cust,
                    :kr, :sr, :hr, :ji, :byr, :jt,
                    :no,
                    :cat, 'system', now())
        """), payload)

    row = conn.execute(text("SELECT count(*) FROM transaksi.invoice")).fetchone()
    count = int(row[0]) if row else 0
    log.info(
        "  invoice: %d baris (jatuh_tempo seragam per batch, "
        "jumlah_invoice = running sum per batch, nomor_invoice per batch).",
        count,
    )
    return count


# ============================================================
# FASE 3b — rebuild pembayaran (1 agen = 1 baris)
# ============================================================
def rebuild_pembayaran(conn) -> int:
    """pembayaran diagregasi per nama_agen — satu agen satu baris.

    Sesuai readme.pembayaran + readme.aturan:
      * grouping key   = nama_agen (tidak ada nama_customer di DDL)
      * jumlah_invoice = SUM dari BATCH TOTALS per agen.
      * pembayaran     = SUM(staging_master.pembayaran) per agen.
      * sisa_tagihan   = GENERATED (jumlah_invoice − pembayaran) di DDL.

    [A.9/A.60] KOREKSI PENTING:
      Sebelumnya `jumlah_invoice` dihitung dengan
          SUM(invoice.jumlah_invoice) per agen.
      Namun `invoice.jumlah_invoice` adalah RUNNING SUM per batch, sehingga
      menjumlahkan SEMUA baris menyebabkan over-count. Contoh batch 3 baris
      (100, 300, 600) → SUM = 1000, padahal batch total = 600.
      Perbaikan: ambil MAX(jumlah_invoice) per (agen, batch) — yang sama
      dengan total batch — lalu SUM kan lintas batch.
    """
    # -------- Hitung batch totals per agen --------
    # MAX(jumlah_invoice) per (nama_agen, batch_id) = total batch
    # (karena running sum, baris terakhir per batch = total batch).
    batch_totals: dict[str, float] = defaultdict(float)
    for r in conn.execute(text("""
        SELECT nama_agen, batch_id, MAX(jumlah_invoice) AS batch_total
          FROM transaksi.invoice
         WHERE nama_agen IS NOT NULL
           AND nama_agen <> ''
         GROUP BY nama_agen, batch_id
    """)).fetchall():
        batch_totals[r.nama_agen] += float(r.batch_total or 0)

    # -------- Ambil metadata + pembayaran per baris invoice --------
    rows = conn.execute(text("""
        SELECT
            i.master_id,
            i.penjualan_id,
            i.invoice_id,
            i.batch_id,
            i.tanggal,
            i.nama_agen,
            sm.pembayaran AS pembayaran_raw,
            sm.catatan    AS catatan_raw
          FROM transaksi.invoice i
          JOIN transaksi.staging_master sm ON sm.master_id = i.master_id
         WHERE i.nama_agen IS NOT NULL
           AND i.nama_agen <> ''
    """)).fetchall()

    groups: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "master_id":    None,
            "penjualan_id": None,
            "invoice_id":   None,
            "batch_id":     None,
            "tanggal":      None,
            "pembayaran":   0.0,
            "catatan":      None,
        }
    )
    for r in rows:
        g = groups[r.nama_agen]
        g["master_id"]    = max(g["master_id"]    or 0, r.master_id    or 0)
        g["penjualan_id"] = max(g["penjualan_id"] or 0, r.penjualan_id or 0)
        g["invoice_id"]   = max(g["invoice_id"]   or 0, r.invoice_id   or 0)
        if g["batch_id"] is None:
            g["batch_id"] = r.batch_id
        if g["tanggal"] is None or (r.tanggal and r.tanggal > g["tanggal"]):
            g["tanggal"] = r.tanggal
        byr = parse_number(r.pembayaran_raw)
        if byr is not None:
            g["pembayaran"] += byr
        if g["catatan"] is None and r.catatan_raw:
            g["catatan"] = r.catatan_raw

    payload = []
    for ag, g in groups.items():
        payload.append({
            "mid":  g["master_id"]    or None,
            "pid":  g["penjualan_id"] or None,
            "iid":  g["invoice_id"]   or None,
            "bid":  g["batch_id"],
            "tgl":  g["tanggal"],
            "ag":   ag,
            # [A.7/A.9] SUM(batch_total) per agen — bukan SUM(running sum).
            "ji":   batch_totals.get(ag, 0.0),
            "byr":  g["pembayaran"],
            "ct":   g["catatan"],
        })

    if payload:
        conn.execute(text("""
            INSERT INTO transaksi.pembayaran
                (master_id, penjualan_id, invoice_id, batch_id,
                 tanggal, nama_agen,
                 jumlah_invoice, pembayaran,
                 catatan, create_by, create_at)
            VALUES (:mid, :pid, :iid, :bid,
                    :tgl, :ag,
                    :ji, :byr,
                    :ct, 'system', now())
        """), payload)

    row = conn.execute(text("SELECT count(*) FROM transaksi.pembayaran")).fetchone()
    count = int(row[0]) if row else 0
    log.info(
        "  pembayaran: %d baris (1 agen = 1 baris; jumlah_invoice = "
        "SUM dari batch totals; sisa_tagihan GENERATED).",
        count,
    )
    return count


# ============================================================
# FASE 3c — rebuild komisi (agregat per agen)
# ============================================================
def rebuild_komisi(conn) -> int:
    """komisi diagregasi per nama_agen.

    Per readme.komisi + readme.aturan:
      * saldo = SUM(kredit) − SUM(debit)   (BUKAN SUM(saldo))
      * catatan dari staging_master.catatan
      * kredit/debit dari staging_master (sudah sesuai A.22/A.23 di sumber).
    """
    rows = conn.execute(text("""
        SELECT
            p.penjualan_id, p.master_id, p.batch_id, p.tanggal,
            p.nama_agen, p.nama_customer,
            p.kristal, p.serut, p.harga, p.jumlah,
            sm.debit   AS debit_raw,
            sm.kredit  AS kredit_raw,
            sm.catatan AS catatan_raw
          FROM transaksi.penjualan p
          JOIN transaksi.staging_master sm ON sm.master_id = p.master_id
    """)).fetchall()

    groups: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "master_id": None,
            "penjualan_id": None,
            "batch_id": None,
            "tanggal": None,
            "nama_customer": None,
            "kristal": 0.0,
            "serut": 0.0,
            "harga": 0.0,
            "jumlah": 0.0,
            "debit": 0.0,
            "kredit": 0.0,
            "catatan": None,
        }
    )
    for r in rows:
        g = groups[r.nama_agen]
        g["master_id"] = max(g["master_id"] or 0, r.master_id or 0)
        g["penjualan_id"] = max(g["penjualan_id"] or 0, r.penjualan_id or 0)
        if g["batch_id"] is None:
            g["batch_id"] = r.batch_id
        if g["tanggal"] is None or (r.tanggal and r.tanggal > g["tanggal"]):
            g["tanggal"] = r.tanggal
        if g["nama_customer"] is None:
            g["nama_customer"] = r.nama_customer
        g["kristal"] += float(r.kristal or 0)
        g["serut"] += float(r.serut or 0)
        g["harga"] = max(g["harga"], float(r.harga or 0))
        g["jumlah"] += float(r.jumlah or 0)
        d = parse_number(r.debit_raw)
        k = parse_number(r.kredit_raw)
        if d is not None:
            g["debit"] += d
        if k is not None:
            g["kredit"] += k
        if g["catatan"] is None and r.catatan_raw:
            g["catatan"] = r.catatan_raw

    payload = []
    for ag, g in groups.items():
        payload.append({
            "mid": g["master_id"] or None,
            "pid": g["penjualan_id"] or None,
            "bid": g["batch_id"],
            "tgl": g["tanggal"],
            "ag": ag,
            "cust": g["nama_customer"],
            "kr": g["kristal"],
            "sr": g["serut"],
            "hr": g["harga"],
            "jm": g["jumlah"],
            "kr_": g["kredit"],
            "db": g["debit"],
            # saldo = SUM(kredit) − SUM(debit), per readme.komisi
            "saldo": g["kredit"] - g["debit"],
            "ct": g["catatan"],
        })

    if payload:
        conn.execute(text("""
            INSERT INTO transaksi.komisi
                (master_id, penjualan_id, batch_id,
                 tanggal, nama_agen, nama_customer,
                 kristal, serut, harga, jumlah,
                 kredit, debit, saldo,
                 catatan, keterangan,
                 create_by, create_at)
            VALUES (:mid, :pid, :bid,
                    :tgl, :ag, :cust,
                    :kr, :sr, :hr, :jm,
                    :kr_, :db, :saldo,
                    :ct, NULL,
                    'system', now())
        """), payload)

    row = conn.execute(text("SELECT count(*) FROM transaksi.komisi")).fetchone()
    count = int(row[0]) if row else 0
    log.info("  komisi: %d baris (agregat per agen).", count)
    return count


# ============================================================
# FASE 3d — rebuild piutang (1 agen = 1 baris)
# ============================================================
def rebuild_piutang(conn) -> int:
    """piutang diagregasi per nama_agen — satu agen satu baris.

    Sesuai readme.piutang + readme.aturan:
      * kristal          = SUM(invoice.kristal)         per agen
      * serut            = SUM(invoice.serut)           per agen
      * harga            = MAX(invoice.harga)           per agen
      * jumlah           = (kristal + serut) × harga    → computed di Python [A.49]
      * jatuh_tempo      = MAX(invoice.jatuh_tempo)     per agen
      * jumlah_invoice   = COPY dari pembayaran.jumlah_invoice
      * pembayaran       = COPY dari pembayaran.pembayaran
      * piutang_berjalan = **COPY dari pembayaran.sisa_tagihan** [A.9]
      * penjualan_id     = MAX(invoice.penjualan_id)    per agen
      * catatan          = staging_master.catatan (baris terakhir per agen)

    [A.35/A.42] SEMUA agen disimpan — termasuk yang lunas
    (piutang_berjalan = 0) dan yang kelebihan bayar (piutang_berjalan < 0).
    Tidak ada skip.
    """
    # -------- Agregat invoice per agen --------
    inv_rows = conn.execute(text("""
        SELECT
            i.nama_agen,
            MAX(i.master_id)      AS master_id,
            MAX(i.invoice_id)     AS invoice_id,
            MAX(i.batch_id)       AS batch_id,
            MAX(i.penjualan_id)   AS penjualan_id,
            MAX(i.tanggal)        AS tanggal,
            SUM(i.kristal)        AS kristal,
            SUM(i.serut)          AS serut,
            MAX(i.harga)          AS harga,
            MAX(i.jatuh_tempo)    AS jatuh_tempo
          FROM transaksi.invoice i
         WHERE i.nama_agen IS NOT NULL
           AND i.nama_agen <> ''
         GROUP BY i.nama_agen
    """)).fetchall()

    # -------- COPY dari tabel pembayaran --------
    pb_rows = conn.execute(text("""
        SELECT nama_agen, jumlah_invoice, pembayaran, sisa_tagihan
          FROM transaksi.pembayaran
         WHERE nama_agen IS NOT NULL
           AND nama_agen <> ''
    """)).fetchall()
    pb_map: dict[str, dict] = {
        r.nama_agen: {
            "jumlah_invoice": float(r.jumlah_invoice or 0),
            "pembayaran":     float(r.pembayaran     or 0),
            "sisa_tagihan":   float(r.sisa_tagihan   or 0),
        }
        for r in pb_rows
    }

    # -------- Catatan per agen (baris terakhir staging) --------
    cat_rows = conn.execute(text("""
        SELECT DISTINCT ON (nama_agen)
               nama_agen, catatan
          FROM transaksi.staging_master
         WHERE nama_agen IS NOT NULL
           AND nama_agen <> ''
           AND catatan IS NOT NULL
           AND catatan <> ''
         ORDER BY nama_agen, master_id DESC
    """)).fetchall()
    cat_map: dict[str, str] = {r.nama_agen: r.catatan for r in cat_rows}

    # -------- Bangun payload --------
    payload = []
    skipped_no_pembayaran = 0
    for r in inv_rows:
        pb = pb_map.get(r.nama_agen)
        if pb is None:
            # Agen tanpa baris pembayaran (seharusnya tidak terjadi bila
            # penjualan ada, karena pembayaran dibangun dari invoice).
            skipped_no_pembayaran += 1
            continue

        # [A.9] piutang_berjalan = COPY dari pembayaran.sisa_tagihan.
        # Boleh 0 (lunas — A.35) atau < 0 (kelebihan bayar — A.42).
        piutang_berjalan = pb["sisa_tagihan"]

        kristal = float(r.kristal or 0)
        serut   = float(r.serut   or 0)
        harga   = float(r.harga   or 0)
        # [A.49] F = Harga × (Kristal + Serut) — di sini agregat per agen.
        jumlah  = (kristal + serut) * harga

        payload.append({
            "mid": r.master_id,
            "iid": r.invoice_id,
            "bid": r.batch_id,
            "pid": r.penjualan_id,          # penjualan_id disertakan
            "tgl": r.tanggal,
            "ag":  r.nama_agen,
            "kr":  kristal,
            "sr":  serut,
            "hr":  harga,
            "jm":  jumlah,
            "jt":  r.jatuh_tempo,
            "ji":  pb["jumlah_invoice"],      # COPY dari pembayaran
            "byr": pb["pembayaran"],          # COPY dari pembayaran
            "pb":  piutang_berjalan,          # COPY dari sisa_tagihan
            "ct":  cat_map.get(r.nama_agen),
        })

    if payload:
        conn.execute(text("""
            INSERT INTO transaksi.piutang
                (master_id, invoice_id, batch_id, penjualan_id,
                 tanggal, nama_agen,
                 kristal, serut, harga, jumlah,
                 jatuh_tempo, jumlah_invoice, pembayaran, piutang_berjalan,
                 catatan, create_by, create_at)
            VALUES (:mid, :iid, :bid, :pid,
                    :tgl, :ag,
                    :kr, :sr, :hr, :jm,
                    :jt, :ji, :byr, :pb,
                    :ct, 'system', now())
        """), payload)

    row = conn.execute(text("SELECT count(*) FROM transaksi.piutang")).fetchone()
    count = int(row[0]) if row else 0
    log.info(
        "  piutang: %d baris (1 agen = 1 baris; piutang_berjalan = COPY "
        "pembayaran.sisa_tagihan; %d agen tanpa pembayaran di-skip).",
        count, skipped_no_pembayaran,
    )
    return count


# ============================================================
# FASE 3e — rebuild pendapatan
# ============================================================
def rebuild_pendapatan(conn) -> int:
    """pendapatan 1:1 dengan penjualan.

    Mengikuti readme.pendapatan + readme.aturan:
      - master_id, penjualan_id, invoice_id, batch_id, tanggal,
        nama_agen, nama_customer dari penjualan.
      - [A.50] Pendapatan diakui saat transaksi penjualan → 1:1 penjualan.
      - [A.51] Invoice hanya dokumen tagihan, bukan pendapatan baru.
      - pembayaran_id = MAX(pembayaran_id) per nama_agen.
        (`readme.pendapatan` menyatakan per grup (nama_agen, nama_customer),
         namun `pembayaran` di DDL sudah unik per nama_agen — 1 agen = 1
         baris — sehingga grouping cukup pada `nama_agen`.)
      - total_transaksi = penjualan.total.
      - pembayaran = staging_master.pembayaran.
      - status = staging_master.status_invoice.
      - catatan = staging_master.catatan.
    """
    pb_rows = conn.execute(text("""
        SELECT nama_agen, MAX(pembayaran_id) AS pembayaran_id
          FROM transaksi.pembayaran
         WHERE nama_agen IS NOT NULL AND nama_agen <> ''
         GROUP BY nama_agen
    """)).fetchall()
    pb_map: dict[str, int] = {
        r.nama_agen: int(r.pembayaran_id)
        for r in pb_rows if r.pembayaran_id
    }

    rows = conn.execute(text("""
        SELECT
            p.penjualan_id, p.master_id, p.batch_id, p.tanggal,
            p.nama_agen, p.nama_customer, p.total,
            i.invoice_id,
            sm.pembayaran,
            sm.status_invoice,
            sm.catatan
          FROM transaksi.penjualan p
          LEFT JOIN transaksi.invoice i ON i.penjualan_id = p.penjualan_id
          LEFT JOIN transaksi.staging_master sm ON sm.master_id = p.master_id
    """)).fetchall()

    payload = []
    for r in rows:
        payload.append({
            "mid": r.master_id,
            "pid": r.penjualan_id,
            "iid": r.invoice_id,
            "pbid": pb_map.get(r.nama_agen),
            "bid": r.batch_id,
            "tgl": r.tanggal,
            "ag": r.nama_agen,
            "cust": r.nama_customer,
            "total": float(r.total or 0),
            "byr": parse_number(r.pembayaran),
            "status": r.status_invoice,
            "ct": r.catatan,
        })

    if payload:
        conn.execute(text("""
            INSERT INTO transaksi.pendapatan
                (master_id, penjualan_id, invoice_id, pembayaran_id,
                 batch_id, tanggal, nama_agen, nama_customer,
                 total_transaksi, pembayaran, status, catatan,
                 create_by, create_at)
            VALUES (:mid, :pid, :iid, :pbid,
                    :bid, :tgl, :ag, :cust,
                    :total, :byr, :status, :ct,
                    'system', now())
        """), payload)

    row = conn.execute(text("SELECT count(*) FROM transaksi.pendapatan")).fetchone()
    count = int(row[0]) if row else 0
    log.info("  pendapatan: %d baris.", count)
    return count


# ============================================================
# MAIN
# ============================================================
def _truncate_all(conn) -> None:
    """Kosongkan seluruh tabel target dalam satu perintah (CASCADE + RESTART)."""
    conn.execute(text("""
        TRUNCATE
            transaksi.pendapatan,
            transaksi.piutang,
            transaksi.pembayaran,
            transaksi.komisi,
            transaksi.invoice,
            transaksi.penjualan,
            transaksi.batch,
            transaksi.agen,
            transaksi.customer
        RESTART IDENTITY CASCADE
    """))
    log.info("  Tabel target dikosongkan (kecuali staging_master & termin).")


def _summary(conn) -> None:
    rows = conn.execute(text("""
        SELECT 'staging_master' AS tbl, count(*) FROM transaksi.staging_master
        UNION ALL SELECT 'termin',    count(*) FROM transaksi.termin
        UNION ALL SELECT 'batch',     count(*) FROM transaksi.batch
        UNION ALL SELECT 'agen',      count(*) FROM transaksi.agen
        UNION ALL SELECT 'customer',  count(*) FROM transaksi.customer
        UNION ALL SELECT 'penjualan', count(*) FROM transaksi.penjualan
        UNION ALL SELECT 'invoice',   count(*) FROM transaksi.invoice
        UNION ALL SELECT 'pembayaran',count(*) FROM transaksi.pembayaran
        UNION ALL SELECT 'komisi',    count(*) FROM transaksi.komisi
        UNION ALL SELECT 'piutang',   count(*) FROM transaksi.piutang
        UNION ALL SELECT 'pendapatan',count(*) FROM transaksi.pendapatan
    """)).fetchall()
    log.info("=== RINGKASAN ===")
    for r in rows:
        log.info("  %-16s %8d", r[0], int(r[1]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="Hitung & tampilkan rencana tanpa menulis DB.")
    args = parser.parse_args(argv)

    if args.dry_run:
        log.info("=== DRY-RUN (tidak ada penulisan DB) ===")
        with pg_engine.connect() as conn:
            agen_termins = derive_agen_termin(conn)
            distinct = sorted(set(agen_termins.values()))
            log.info("  Distinct termin (hari): %s", distinct)
            log.info("  Distribusi:")
            for hari, cnt in Counter(agen_termins.values()).most_common():
                log.info("    %3d hari → %d agen", hari, cnt)
        return 0

    with pg_engine.begin() as conn:
        log.info("=== TRUNCATE tabel downstream ===")
        _truncate_all(conn)

        log.info("=== FASE 1a — derive termin per agen (gab jatuh_tempo + boundary) ===")
        agen_termins = derive_agen_termin(conn)
        distinct_hari = sorted(set(agen_termins.values()))
        log.info("  Distinct termin (hari): %s", distinct_hari)
        for agen, hari in agen_termins.items():
            log.info("    agen %-15s → termin %d hari", agen, hari)

        log.info("=== FASE 1b — populate termin ===")
        termin_map = populate_termin(conn, set(distinct_hari))

        log.info("=== FASE 1c — populate batch (per agen, size termin.hari) ===")
        master_to_batch = populate_batch(conn, agen_termins)

        log.info("=== FASE 1d — populate agen ===")
        populate_agen(conn, agen_termins, termin_map)

        log.info("=== FASE 1e — populate customer ===")
        populate_customer(conn)

        log.info("=== FASE 2 — rebuild penjualan (sortir: customer → agen → tanggal) ===")
        rebuild_penjualan(conn, master_to_batch)

        log.info("=== FASE 3a — rebuild invoice ===")
        rebuild_invoice(conn)

        log.info("=== FASE 3b — rebuild pembayaran ===")
        rebuild_pembayaran(conn)

        log.info("=== FASE 3c — rebuild komisi ===")
        rebuild_komisi(conn)

        log.info("=== FASE 3d — rebuild piutang ===")
        rebuild_piutang(conn)

        log.info("=== FASE 3e — rebuild pendapatan ===")
        rebuild_pendapatan(conn)

        _summary(conn)

    log.info("Selesai.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())