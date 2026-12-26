================================================================
TUJUAN
================================================================

Direktori `src/formatters` menyediakan lapisan formatting untuk
output laporan SISTADIM. Modul di dalamnya bertugas mengubah
data mentah (list of dict atau string) menjadi teks siap tampil
untuk user, khususnya format WhatsApp.

Lapisan ini hanya menghasilkan TEKS. Tidak ada logika bisnis,
tidak ada akses database, dan tidak ada pemanggilan gateway.

Semua template kanonik dan konstanta format dipusatkan di
`src.ui` (emojis, mobile, response_format, templates). Modul
di `src/formatters` bertindak sebagai fasade kompatibilitas
yang memanggil helper dari `src.ui`.

================================================================
STRUKTUR DIREKTORI
================================================================

src/formatters/
├── __init__.py
├── input_formatter.py
├── output_formatter.py
├── table_formatter.py
└── template_formatter.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/formatters/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.formatters`.
  - Mengekspor API publik utama: `format_output`.

EKSPOR:
  - format_output

CATATAN:
  - Import `from src.formatters import format_output` akan
    memuat `output_formatter`.

----------------------------------------------------------------
FILE: src/formatters/input_formatter.py
----------------------------------------------------------------
FUNGSI:
  - Placeholder untuk formatter input.
  - Saat ini kosong (tidak ada logika).

CATATAN:
  - Formatting input dilakukan di `src/whatsapp/crud.py` dan
    `src/chatbot/crud_menu.py`.
  - Modul ini disediakan untuk potensi pengembangan lanjutan.

----------------------------------------------------------------
FILE: src/formatters/output_formatter.py
----------------------------------------------------------------
FUNGSI:
  - Output formatter V2 untuk laporan SISTADIM.
  - Mengubah data hasil report menjadi teks WhatsApp siap kirim.
  - Memetakan alias kolom legacy ke field presentasi kanonik.

KONSTANTA:
  - REPORT_COLUMNS
      Mapping report_type → list kolom presentasi:
        delivery    → [delivery_id, tanggal_pengiriman,
                       nama_customer, no_mobil, nama_supir,
                       nama_kenek, nama_produk, type_produk,
                       berat_satuan, berat_total, keterangan]
        production  → [production_id, waktu_produksi, shift,
                       nama_produk, type_produk, berat_satuan,
                       satuan, mesin_1, mesin_2, mesin_3,
                       stock_awal, jumlah]
        receivable  → [invoice_id, nama_customer, status,
                       jenis_pembayaran, tanggal_jatuh_tempo,
                       tanggal_request, nama_produk, type_produk,
                       quantity_kg, harga, jumlah]
        unpaid      → [customer_id, tanggal_invoice,
                       nama_customer, nama_product,
                       type_product, berat_satuan_kg, subtotal,
                       jumlah]
        due_today   → [invoice_id, nama_customer, status,
                       jenis_pembayaran, tanggal_jatuh_tempo,
                       tanggal_request, nama_produk, type_produk,
                       quantity_kg, harga, jumlah]

FUNGSI:
  - _display_rows(report_type, result) -> list[dict]
      Memetakan alias kolom legacy/source ke field presentasi:
        no_mobil      ← nomor_kendaraan | no_kendaraan
        nama_customer ← name_customer | customer_name
        nama_produk   ← nama_product | name_product
        type_produk   ← type_product
        berat_satuan  ← berat_satuan_kg
        quantity_kg   ← quantity | berat_total | berat_satuan_kg
        harga         ← harga_rp | price
        tanggal_request ← tanggal_invoice | tanggal
        waktu_produksi ← tanggal_produksi
        jumlah        ← subtotal (jika kosong)

  - _format_rows(report_type, result) -> str
      Memanggil `format_table` dengan kolom sesuai REPORT_COLUMNS.

  - format_output(report_type, result) -> str
      Entry point utama:
        * report_type divalidasi terhadap REPORT_COLUMNS.
        * Jika result str → build_report_template dengan string.
        * Jika result list:
            - Filter hanya Mapping.
            - Jika ada data → format_table + build_report_template.
            - Jika kosong → empty_state + build_report_template.
        * Jika tipe lain → raise TypeError.

CATATAN:
  - Seluruh formatting akhirnya didelegasikan ke `src.ui`.
  - Tidak ada literal emoji/separator di modul ini.

----------------------------------------------------------------
FILE: src/formatters/table_formatter.py
----------------------------------------------------------------
FUNGSI:
  - Memformat list of dict menjadi tabel teks sederhana yang
    ramah WhatsApp (kolom dipisah " | ").

FUNGSI:
  - format_table(rows, columns) -> str
      Alur:
        1. Konversi rows ke list.
        2. Jika kosong → return "".
        3. Normalisasi kolom (strip, buang kosong).
        4. Buat header dari nama kolom (underscore → spasi,
           title case).
        5. Buat garis pemisah dengan "-+-".
        6. Untuk setiap row: ambil nilai per kolom (default ""),
           konversi ke string, gabung dengan " | ".
        7. Return string multi-baris.

CATATAN:
  - Output baris pertama = header.
  - Baris kedua = pemisah kolom.
  - Nilai None dikonversi ke string kosong.
  - Jika tidak ada kolom valid → return "".
  - Format ini bukan tabel WhatsApp ber-emoji; hanya plain
    separator untuk output tabular sederhana.

----------------------------------------------------------------
FILE: src/formatters/template_formatter.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk report template.
  - Single source of truth ada di `src.ui.response_format`:
      REPORT_TITLES, REPORT_TITLE_EMOJI, report_block,
      report_emoji, report_title.

FUNGSI:
  - get_report_title(report_type) -> str
      Memanggil `report_title(report_type)` dari `src.ui`.

  - build_report_template(report_type, body) -> str
      Membangun pesan WhatsApp final:
        emoji = report_emoji(report_type)
        title = get_report_title(report_type)
        return report_block(emoji, title, body)

CATATAN:
  - Modul ini tidak menyimpan literal judul/emoji; semuanya
    diambil dari `src.ui`.
  - Memastikan pemanggil lama (output_formatter) tidak perlu
    diubah.

================================================================
ALUR PEMFORMATAN
================================================================

DATA REPORT (list[dict] atau str)
        │
        ▼
ResponseBuilder.build / build_from_command_result
        │
        ▼
format_output(report_type, result)
        │
        ├─ report_type → REPORT_COLUMNS[report_type]
        ├─ _display_rows: normalisasi alias kolom
        ├─ _format_rows → format_table
        └─ build_report_template → report_block
                │
                ▼
        TEKS WHATSAPP FINAL

Contoh report_type yang didukung:
  - delivery
  - production
  - receivable
  - unpaid
  - due_today

================================================================
CATATAN UMUM
================================================================

1. Lapisan `src/formatters` hanya menghasilkan teks; tidak ada
   logika bisnis.
2. Semua template kanonik (judul, emoji, separator) dipusatkan
   di `src.ui`.
3. `format_output` adalah entry point utama yang dipakai oleh
   `ResponseBuilder`.
4. `format_table` menghasilkan tabel plain untuk kasus tabular
   sederhana; bukan format emoji WhatsApp.
5. `input_formatter.py` masih kosong dan disediakan untuk
   pengembangan lanjutan.
6. Modul ini tidak menyentuh database, gateway, atau state apa
   pun; murni transformasi teks.

================================================================
SELESAI
================================================================