# scripts/db/seed_filter_grammar.py
"""Reset dan seed ulang security.filter_grammar.

Sumber data (data-driven, BUKAN asumsi):
    a. Backend — `src/services/query_filter.py`:
       filter_key yang DIKONSUMSI `filter_rows` tetapi TIDAK diproduksi
       oleh static parser `_regex_parse_nlq`. Lihat audit A.3.
    b. `Master Data/format Respon UI/list_chat.txt`:
       skenario user yang membutuhkan filter DB-driven.
    c. `keyword.xlsx` (kolom `filtering_grammar`):
       filter_key eksplisit per skenario.

Pemetaan skenario (bukti):
    - 08-7  "komisi saldo minimal 50000"       → min_saldo
    - 08-8  "komisi saldo maksimal 30000"      → max_saldo
    - 08-9  "komisi saldo 20000 sampai 60000"  → min_saldo + max_saldo
    - 08-13 "komisi urutkan saldo terbesar"    → sort_by=saldo
    - 09-10 "penagihan urutkan sisa terbesar"  → sort_by=sisa
              (redundan dengan static [FIX-T12]; dipertahankan sebagai
               self-documenting DB layer)
    - 03-19/08-15/09-12 "cari X"               → q=X
    - 04-R12 "top N …"                         → limit=N
    - 07-R19 "N invoice terakhir"              → latest=N
    - 10-7   "agen overdue N hari"             → overdue_days=N
    - 01-R16/08-R20/09-R18 "validasi X"        → validate=X
    - 01-R11 "stok akhir"                      → stock=akhir
    - 01-R9/02-R13/07-R18 "tanpa/kosong X"     → missing=X
    - Bug #2 "laporan invoice <name>"          → nama_customer

Keterbatasan (WAJIB dibaca, di luar cakupan A):
    - `sort_dir=desc` untuk kata "terbesar" TIDAK bisa diproduksi lewat
      seed karena `_apply_transform` di `intent_registry.py` hanya
      mendukung identity/upper/lower/zero_pad_2/date_dd_mm_yyyy/
      month_name_to_mm/month_name_to_mm_yyyy_current. Perbaikan butuh
      perubahan kode (di luar scope).
    - `find_parameter` di `query_filter.py` masih menangkap frasa seperti
      "komisi saldo minimal 50000" sebagai `name` (greedy). Perbaikan
      butuh perubahan kode (di luar scope).
    - [AMBIGU] `validate` di keyword.xlsx memakai nilai bahasa Inggris
      (`validate=stock`), sedangkan `filter_rows` (tidak disertakan)
      mungkin mengharapkan "stok". Pattern di bawah capture literal
      apa yang user ketik (Indonesia `stok`/`saldo`/`sisa`) — perlu
      verifikasi `query_filter.py` untuk konfirmasi normalisasi.

Penggunaan:
    python -m scripts.db.seed_filter_grammar --dry-run   # preview
    python -m scripts.db.seed_filter_grammar             # apply
    python -m scripts.db.seed_filter_grammar --no-reset  # append only

[FIX-CROSS-SEED] Tabel `security.filter_grammar` DIKELOLA BERSAMA
dua seed script:
  * `scripts/db/seed_intent_registry.py::_FILTER_GRAMMAR_SEED`
    → 15 baris, 11 filter_key (nama_customer, sub_agent, produk,
      mobil, supir, warna, batch_index, sort_by ×4, sort_dir ×2,
      page, page_size)
  * file ini (`SEED_ROWS`)
    → 14 baris:
        - min_saldo ×2, max_saldo ×2, sort_by ×2       (3 filter_key)
        - q, limit, latest, overdue_days, validate,
          stock, missing                                (7 filter_key)
        - nama_customer (fallback Bug #2)              (1 filter_key)
Total target aktif setelah kedua script dijalankan: 29 baris.

Kedua script menggunakan **delete-by-(filter_key, pattern) persis**
sehingga urutan run TIDAK berpengaruh dan satu sama lain tidak
saling menghapus. TRUNCATE global DIHAPUS karena akan menghapus
15 baris milik seed_intent_registry.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("seed_filter_grammar")


# ============================================================
# SEED ROWS — setiap baris = (filter_key, pattern, priority,
#                              transform, extract_group)
# Sumber: backend (filter_rows consumers) + list_chat.txt
#         + keyword.xlsx kolom `filtering_grammar`
# ============================================================
SEED_ROWS: list[dict] = [
    # ============================================================
    # [08-7] "komisi saldo minimal 50000" → {min_saldo: "50000"}
    # ============================================================
    {
        "filter_key": "min_saldo",
        "pattern": (
            r"\bsaldo\s+(?:minimal|min|di\s*atas|lebih\s*dari|>=?)"
            r"\s*(?:rp\s*)?([\d.,]+(?:\s*(?:juta|jt|ribu|rb))?)\b"
        ),
        "priority": 100,
        "transform": "identity",
        "extract_group": 1,
        "description": "08-7: komisi saldo minimal N",
    },
    # ============================================================
    # [08-8] "komisi saldo maksimal 30000" → {max_saldo: "30000"}
    # ============================================================
    {
        "filter_key": "max_saldo",
        "pattern": (
            r"\bsaldo\s+(?:maksimal|maks|max|di\s*bawah|kurang\s*dari|<=?)"
            r"\s*(?:rp\s*)?([\d.,]+(?:\s*(?:juta|jt|ribu|rb))?)\b"
        ),
        "priority": 100,
        "transform": "identity",
        "extract_group": 1,
        "description": "08-8: komisi saldo maksimal N",
    },
    # ============================================================
    # [08-9] "komisi saldo 20000 sampai 60000"
    #        → {min_saldo: "20000", max_saldo: "60000"}
    # Dua pattern terpisah karena filter_grammar hanya mengisi satu
    # filter_key per pattern. Prioritas 90 (diproses sebelum direct)
    # tidak menimbulkan konflik — direct pattern membutuhkan
    # "minimal/maksimal" sehingga tidak match input "X sampai Y".
    # ============================================================
    {
        "filter_key": "min_saldo",
        "pattern": (
            r"\bsaldo\s+(?:rp\s*)?"
            r"([\d.,]+(?:\s*(?:juta|jt|ribu|rb))?)"
            r"\s+(?:sampai|s\.d\.?|hingga|s/d)\s+"
        ),
        "priority": 90,
        "transform": "identity",
        "extract_group": 1,
        "description": "08-9: saldo X sampai Y → min_saldo=X",
    },
    {
        "filter_key": "max_saldo",
        "pattern": (
            r"\bsaldo\s+[\d.,]+(?:\s*(?:juta|jt|ribu|rb))?\s+"
            r"(?:sampai|s\.d\.?|hingga|s/d)\s+"
            r"(?:rp\s*)?([\d.,]+(?:\s*(?:juta|jt|ribu|rb))?)\b"
        ),
        "priority": 90,
        "transform": "identity",
        "extract_group": 1,
        "description": "08-9: saldo X sampai Y → max_saldo=Y",
    },
    # ============================================================
    # [08-13] "komisi urutkan saldo terbesar" → {sort_by: "saldo"}
    # (sort_dir=desc TIDAK bisa via seed — lihat header docstring)
    # ============================================================
    {
        "filter_key": "sort_by",
        "pattern": (
            r"\b(?:urutkan|sortir|sort)\s+(?:berdasarkan\s+)?"
            r"(saldo|komisi)\b"
        ),
        "priority": 100,
        "transform": "lower",
        "extract_group": 1,
        "description": "08-13: urutkan saldo/komisi → sort_by",
    },
    # ============================================================
    # [09-10] "penagihan urutkan sisa terbesar" → {sort_by: "sisa"}
    # Redundan dengan static [FIX-T12] tapi dipertahankan sebagai
    # self-documenting DB layer; tidak menimbulkan konflik karena
    # kedua lapisan menghasilkan nilai identik.
    # ============================================================
    {
        "filter_key": "sort_by",
        "pattern": (
            r"\b(?:urutkan|sortir|sort)\s+(?:berdasarkan\s+)?"
            r"(sisa)(?:\s+tagihan)?\b"
        ),
        "priority": 100,
        "transform": "identity",
        "extract_group": 1,
        "description": "09-10: urutkan sisa (tagihan) → sort_by",
    },

    # ============================================================
    # [FIX-KEYWORD-XLSX] filter_key tambahan dari keyword.xlsx
    # ============================================================

    # ------------------------------------------------------------
    # 03-19 "cari penjualan X" / 08-15 "cari komisi X" /
    # 09-12 "cari penagihan X" → q=X
    # ------------------------------------------------------------
    {
        "filter_key": "q",
        "pattern": (
            r"\bcari\s+"
            r"(?:penjualan|komisi|penagihan|pembayaran|invoice|produksi)?"
            r"\s*([a-z0-9][a-z0-9 .&'/-]{1,80}?)\s*$"
        ),
        "priority": 110,
        "transform": "identity",
        "extract_group": 1,
        "description": "03-19/08-15/09-12: cari X → q (free search)",
    },

    # ------------------------------------------------------------
    # 04-R12 "top 5 invoice jatuh tempo" / 08-R7 "top saldo komisi"
    # / 01-R5 "top produksi" → limit=N
    # ------------------------------------------------------------
    {
        "filter_key": "limit",
        "pattern": r"\btop\s+(\d{1,3})\b",
        "priority": 100,
        "transform": "identity",
        "extract_group": 1,
        "description": "top N → limit=N (04-R12/08-R7/01-R5)",
    },

    # ------------------------------------------------------------
    # 07-R19 "5 invoice terakhir" → latest=5
    # ------------------------------------------------------------
    {
        "filter_key": "latest",
        "pattern": r"\b(\d{1,3})\s+(?:invoice|penjualan|komisi)\s+terakhir\b",
        "priority": 100,
        "transform": "identity",
        "extract_group": 1,
        "description": "07-R19: N invoice terakhir → latest=N",
    },

    # ------------------------------------------------------------
    # 10-7 "agen overdue 3 hari" → overdue_days=3
    # ------------------------------------------------------------
    {
        "filter_key": "overdue_days",
        "pattern": r"\boverdue\s+(\d{1,3})\s+hari\b",
        "priority": 100,
        "transform": "identity",
        "extract_group": 1,
        "description": "10-7: agen overdue N hari → overdue_days",
    },

    # ------------------------------------------------------------
    # 01-R16 "validasi stok akhir" / 08-R20 "validasi saldo komisi"
    # / 09-R18 "validasi sisa tagihan" → validate={stok,saldo,sisa}
    #
    # [AMBIG] Keyword.xlsx menyebut `validate=stock` (English), tapi
    # pattern ini capture literal input user (Indonesia "stok").
    # Perlu verifikasi `filter_rows` di `query_filter.py` apakah
    # menormalkan "stok" → "stock" atau tidak. Bila tidak, capture
    # akan lolos ke report sebagai "stok" dan report harus
    # menanganinya.
    # ------------------------------------------------------------
    {
        "filter_key": "validate",
        "pattern": r"\b(?:validasi|cek)\s+(stok|stock|saldo|sisa)\b",
        "priority": 100,
        "transform": "lower",
        "extract_group": 1,
        "description": (
            "01-R16/08-R20/09-R18: validasi X → validate=X. "
            "Capture literal (stok|stock|saldo|sisa)."
        ),
    },

    # ------------------------------------------------------------
    # 01-R11 "stok akhir produksi" → stock=akhir
    # ------------------------------------------------------------
    {
        "filter_key": "stock",
        "pattern": r"\bstok\s+(akhir)\b",
        "priority": 100,
        "transform": "lower",
        "extract_group": 1,
        "description": "01-R11: stok akhir → stock=akhir",
    },

    # ------------------------------------------------------------
    # 01-R9 "produk tanpa produksi" / 02-R13 "pengiriman tanpa supir"
    # / 07-R18 "invoice tanpa agen" → missing={produk,supir,mobil,agen}
    # ------------------------------------------------------------
    {
        "filter_key": "missing",
        "pattern": r"\b(?:tanpa|kosong)\s+(produk|supir|mobil|agen)\b",
        "priority": 100,
        "transform": "lower",
        "extract_group": 1,
        "description": "01-R9/02-R13/07-R18: tanpa X → missing=X",
    },

    # ============================================================
    # [FIX-BUG-INVOICE-NAME] Bug #2 — "laporan invoice pak ovral"
    # ============================================================
    # Konteks:
    #   Pattern `nama_customer` di `_FILTER_GRAMMAR_SEED`
    #   (seed_intent_registry.py, priority 45) mensyaratkan prefix
    #   "agen"/"customer"/"pelanggan"/"agent". Tanpa prefix, nama
    #   tidak diekstrak → filter kosong → query tanpa filter.
    #
    # Pattern ini adalah FALLBACK (priority 60 > 45). Hanya dieksekusi
    # bila pattern 45 gagal match.
    #
    # [FIX-BUG2-PREFIX-EXCLUSION] Negative lookahead WAJIB memuat
    # "agen|agent|customer|pelanggan" agar input
    # "laporan invoice agen pak ovral" TIDAK di-capture ulang sebagai
    # "agen pak ovral" (yang akan menimpa hasil benar "pak ovral" dari
    # pattern priority 45 bila `find_filters` memakai last-match-wins).
    #
    # Sub-tipe invoice lain juga dikecualikan agar tidak bentrok:
    #   "jatuh tempo"   → invoice_due_month/week/today/due_soon
    #   "outstanding"   → outstanding
    #   "overdue"       → invoice_overdue
    #   "belum lunas"/"sudah dibayar"/"sudah lunas" → *_paid/_unpaid
    #   "terbesar"      → invoice_top
    #   "terbaru"       → invoice_latest
    #   "per batch/per warna/per status" → *_by_*
    #   "dengan catatan" → invoice_with_note
    #   "tanpa jatuh tempo" → invoice_no_due
    #   "status" + value → invoice_by_status
    #   kata waktu        → invoice_due_* / date
    #
    # `$` anchor: hanya capture nama bila "name" berada di AKHIR
    # input (mencegah menyerap kata kerja lanjutan).
    # ============================================================
    {
        "filter_key": "nama_customer",
        "pattern": (
            r"\b(?:laporan\s+)?invoice\s+"
            r"(?!agen|agent|customer|pelanggan|"
            r"jatuh\s+tempo|outstanding|overdue|belum\s+lunas|"
            r"sudah\s+dibayar|sudah\s+lunas|terbesar|terbaru|"
            r"per\s+batch|per\s+warna|per\s+status|dengan\s+catatan|"
            r"tanpa\s+jatuh\s+tempo|status|hari\s+ini|bulan\s+ini|"
            r"minggu\s+ini|7\s+hari)"
            r"([a-z0-9][a-z0-9 .&'/-]{1,80}?)\s*$"
        ),
        "priority": 60,
        "transform": "identity",
        "extract_group": 1,
        "description": (
            "Bug #2 fallback: 'invoice <name>' (tanpa prefix "
            "agen/customer/pelanggan/agent) → nama_customer. Hanya "
            "aktif bila pattern prioritas 45 tidak match dan tidak "
            "bentrok dengan sub-tipe invoice lain."
        ),
    },
]
# ↑ [FIX-SYNTAX] Hapus `]` ganda yang sebelumnya ada di sini.


# ============================================================
# HELPERS
# ============================================================
def _table_exists(conn) -> bool:
    row = conn.execute(text("""
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'security' AND table_name = 'filter_grammar'
        LIMIT 1
    """)).fetchone()
    return row is not None


def _reset(conn) -> int:
    """[FIX-CROSS-SEED] Hapus HANYA baris (filter_key, pattern) yang
    dikelola file ini. Mengembalikan jumlah baris yang dihapus.

    Alasan: file ini dan `seed_intent_registry._seed_filter_grammar`
    sama-sama menulis ke `security.filter_grammar`. TRUNCATE global
    menghapus 15 baris milik `seed_intent_registry.py`
    (nama_customer, sub_agent, produk, mobil, supir, warna,
    batch_index, sort_by ×4, sort_dir ×2, page, page_size).

    Identifikasi per (filter_key, pattern) persis:
      - tidak menghapus baris dengan filter_key sama tapi pattern
        berbeda (mis. `sort_by` versi static §4.11 di registry,
        atau `nama_customer` versi registry priority 45),
      - idempotent untuk pattern yang tidak berubah.
    """
    deleted = 0
    for r in SEED_ROWS:
        res = conn.execute(text("""
            DELETE FROM security.filter_grammar
            WHERE filter_key = :fk AND pattern = :pat
        """), {"fk": r["filter_key"], "pat": r["pattern"]})
        deleted += res.rowcount or 0
    return deleted


def _insert_rows(conn, rows: list[dict]) -> int:
    written = 0
    for r in rows:
        conn.execute(text("""
            INSERT INTO security.filter_grammar
                (filter_key, pattern, priority, transform,
                 extract_group, is_active)
            VALUES
                (:filter_key, :pattern, :priority, :transform,
                 :extract_group, TRUE)
        """), {
            "filter_key":    r["filter_key"],
            "pattern":       r["pattern"],
            "priority":      int(r.get("priority", 100)),
            "transform":     r.get("transform", "identity"),
            "extract_group": int(r.get("extract_group", 1)),
        })
        written += 1
    return written


def _reset_cache() -> None:
    """Reset cache IntentRegistry agar reload pada request berikutnya."""
    try:
        from src.services.intent_registry import reset_registry
        reset_registry()
        log.info("IntentRegistry cache di-reset.")
    except Exception as exc:  # noqa: BLE001
        log.debug("IntentRegistry reset skip: %s", exc)


# ============================================================
# CLI
# ============================================================
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reset + seed security.filter_grammar."
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="Tampilkan rencana, jangan tulis DB.")
    parser.add_argument("--no-reset", action="store_true",
                        help="Jangan TRUNCATE (append-only).")
    args = parser.parse_args(argv)

    # ------------------------------------------------------------
    # DRY-RUN: tampilkan rencana tanpa menyentuh DB
    # ------------------------------------------------------------
    if args.dry_run:
        log.info("=== DRY-RUN: %d baris akan di-seed ===", len(SEED_ROWS))
        for r in SEED_ROWS:
            log.info(
                "  [%3d] %-15s ← %s",
                r.get("priority", 100),
                r["filter_key"],
                r["pattern"][:80],
            )
        log.info("(tidak ada penulisan DB)")
        return 0

    # ------------------------------------------------------------
    # APPLY
    # ------------------------------------------------------------
    with pg_engine.begin() as conn:
        if not _table_exists(conn):
            log.error(
                "Tabel security.filter_grammar tidak ditemukan. "
                "Jalankan migrasi (drive_watch_setup) lebih dulu."
            )
            return 1

        if not args.no_reset:
            n_del = _reset(conn)
            log.info(
                "RESET: %d baris lama (dikelola file ini) dihapus "
                "(baris milik seed_intent_registry.py TIDAK tersentuh).",
                n_del,
            )

        n = _insert_rows(conn, SEED_ROWS)
        log.info("SEED: %d baris ditulis.", n)

    _reset_cache()
    log.info("Selesai.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())