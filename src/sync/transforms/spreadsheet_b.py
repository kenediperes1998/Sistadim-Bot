# /home/nitesane98/Documents/Sistadim-ERP/src/sync/transforms/spreadsheet_b.py
"""Import Spreadsheet B → staging_master (pure pass-through).

[IMPORT-DIRECT] Tidak ada proses apapun kecuali pemetaan header → kolom.

Aturan:
  1. Header Spreadsheet B dicocokkan PERSIS dengan nama header yang
     didefinisikan di `readme.master` (Skema_PostgreSQL_Transaksi_Database2.xlsx).
  2. Header yang tidak ada → kolom staging_master diisi NULL.
     TIDAK ada header yang wajib.
  3. Nilai dimasukkan APA ADANYA (TEXT) ke staging_master.
  4. Baris yang seluruh kolomnya kosong dilewati.
  5. Kolom `catatan` diambil dari kolom R/S sheet sumber (tanpa header),
     yang diteruskan pemanggil melalui parameter `extra_catatan`.

Tidak ada laporan anomali untuk header yang tidak ada — itu perilaku
normal. Kolom staging_master terkait akan bernilai NULL.

Pemetaan header → kolom staging_master (dari readme.master):

  Header Spreadsheet B        →  kolom staging_master
  ─────────────────────────────────────────────────
  TANGGAL                     →  tanggal
  (nama sheet)                →  nama_agen
  AGEN                        →  nama_customer
  KRISTAL                     →  kristal
  SERUT                       →  serut
  HARGA                       →  harga
  JUMLAH                      →  jumlah
  PIUTANG PER INVOICE         →  total_invoice        (*)
  CATATAN JATUH TEMPO         →  jatuh_tempo
  PEMBAYARAN                  →  pembayaran
  PIUTANG BERJALAN            →  piutang_berjalan     (*)
  JATUH TEMPO                 →  status_invoice
  PENERBITAN INVOICE          →  status_invoice       (alias)
  AMBIL/KIRIM                 →  pengiriman
  Komisi                      →  komisi
  Komisi Nominal              →  debit
  Saldo Komisi                →  saldo
  Komisi Cair                 →  kredit
  (kolom R/S — tanpa header)  →  catatan              (*)

  (*) diubah/ditambahkan mengikuti revisi schema staging_master.
"""
from __future__ import annotations

from typing import Any


# Pemetaan langsung header spreadsheet → kolom staging_master.
# Referensi: Skema_PostgreSQL_Transaksi_Database2.xlsx, sheet readme.master.
_HEADER_TO_COLUMN: dict[str, str] = {
    "TANGGAL":              "tanggal",
    "AGEN":                 "nama_customer",
    "KRISTAL":              "kristal",
    "SERUT":                "serut",
    "HARGA":                "harga",
    "JUMLAH":               "jumlah",
    "PENERBITAN INVOICE":   "status_invoice",
    "CATATAN JATUH TEMPO":  "jatuh_tempo",
    "PIUTANG PER INVOICE":  "total_invoice",       # [FIX] was: jumlah_invoice
    "PEMBAYARAN":           "pembayaran",
    "PIUTANG BERJALAN":     "piutang_berjalan",    # [FIX] header baru
    "AMBIL/KIRIM":          "pengiriman",
    "Komisi":               "komisi",
    "Komisi Nominal":       "debit",
    "Saldo Komisi":         "saldo",
    "Komisi Cair":          "kredit",
}

# Daftar eksplisit seluruh kolom staging_master (non-PK, non-nama_agen).
# PK = master_id; nama_agen ditambahkan terpisah dari nama sheet.
# yang harus selalu ada pada dict hasil, agar kolom yang tidak terpetakan
# tetap diisi NULL eksplisit.
# [FIX] `catatan` sebelumnya tidak ada; `jumlah_invoice` → `total_invoice`.
_ALL_STAGING_COLS: tuple[str, ...] = (
    "tanggal",
    "nama_customer",
    "kristal",
    "serut",
    "harga",
    "jumlah",
    "total_invoice",
    "jatuh_tempo",
    "pembayaran",
    "piutang_berjalan",
    "status_invoice",
    "pengiriman",
    "komisi",
    "debit",
    "kredit",
    "saldo",
    "catatan",
)


def build_staging_master(
    header: list[str],
    rows: list[dict[str, Any]],
    *,
    agen_name: str,
    audit_now: str,
    extra_catatan: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Import langsung baris Spreadsheet B → staging_master.

    Return: (staging_rows, anomalies).

    Anomali selalu kosong untuk alur normal. Header yang tidak ada
    tidak dilaporkan karena bukan kondisi abnormal — kolom terkait
    hanya diisi NULL. `anomalies` disediakan untuk pemakaian di masa
    depan (mis. validasi opsional) dan agar signature fungsi tetap
    kompatibel dengan pemanggil.

    Parameters
    ----------
    header : list[str]
        Header baris pertama tab Spreadsheet B (sudah di-dedup oleh
        `_split_b_rows` di `upsert_engine`).
    rows : list[dict[str, Any]]
        Baris-baris data hasil `_split_b_rows`; setiap dict dipetakan
        oleh header kolom A–Q.
    agen_name : str
        Nama sheet (= nama agen).
    audit_now : str
        Timestamp ISO — saat ini tidak dipakai di staging_master
        (kolom audit ada di tabel downstream), disimpan untuk
        kompatibilitas pemanggil.
    extra_catatan : list[str] | None
        Teks gabungan dari kolom R/S (tanpa header) per baris, sejajar
        indeks dengan `rows`.  [FIX] Sekarang dipakai untuk mengisi
        kolom `catatan`.
    """
    header_set = {str(h).strip() for h in header}
    col_map: dict[str, str] = {
        dst_col: src_header
        for src_header, dst_col in _HEADER_TO_COLUMN.items()
        if src_header in header_set
    }

    staging_rows: list[dict[str, Any]] = []

    for idx, row in enumerate(rows):
        # Skip baris yang benar-benar kosong (semua header bernama kosong).
        if not any(
            str(row.get(h) or "").strip()
            for h in _HEADER_TO_COLUMN
        ):
            continue

        # Pass-through: nilai langsung dari spreadsheet.
        out: dict[str, Any] = {"nama_agen": agen_name}
        for dst_col, src_header in col_map.items():
            out[dst_col] = row.get(src_header)

        # Kolom yang tidak terpetakan → NULL eksplisit.
        for dst_col in _ALL_STAGING_COLS:
            out.setdefault(dst_col, None)

        # [FIX] Isi kolom `catatan` dari extra_catatan (kolom R/S sheet sumber).
        # `extra_catatan` sejajar indeks dengan `rows` (dibangun di
        # `_split_b_rows` tanpa skip baris), sehingga pemetaan idx valid
        # meskipun baris kosong kita skip di atas.
        if extra_catatan is not None and idx < len(extra_catatan):
            extra = extra_catatan[idx]
            out["catatan"] = extra if extra else None
        else:
            out["catatan"] = None

        staging_rows.append(out)

    return staging_rows, []


__all__ = ["build_staging_master"]