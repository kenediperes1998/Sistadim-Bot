================================================================
TUJUAN
================================================================

Direktori `src/reports` menyediakan seluruh modul laporan (reports)
untuk aplikasi SISTADIM. Setiap modul bertugas:

  - Mengambil data dari adapter/service (B/C) atau gateway.
  - Menerapkan filter (periode, agen, shift, produk, dll.).
  - Menyusun output teks format WhatsApp siap kirim.

Modul report TIDAK melakukan mutasi data. Hanya membaca, memfilter,
dan merangkai output. Semua panggilan ke data layer didelegasikan
ke service atau adapter masing-masing.

================================================================
STRUKTUR DIREKTORI
================================================================

src/reports/
├── cctv_report.py
├── invoice_report.py
├── komisi_report.py
├── pembayaran_report.py
├── pendapatan.py
├── pendapatan_report.py
├── pengiriman_report.py
├── penjualan_report.py
├── produksi_report.py
└── riject_report.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/reports/cctv_report.py
----------------------------------------------------------------
FUNGSI:
  - Laporan validasi CCTV (perbandingan qty pengiriman vs qty CCTV).

SUMBER DATA:
  - Tabel `operasional.cctv` via gateway C.
  - Field: mobil, supir_kenek, nama_produk, qty_pengiriman,
    qty_cctv, selisih, status, validated_by, validated_at,
    catatan, _source_sheet.

KELAS:
  - CCTVReport
      Konstanta:
        - DISPLAY_LIMIT = MAX_ITEMS
        - MAX_PAGE_SIZE = 100

      Constructor:
        CCTVReport(client=None)

      Method publik:
        - generate(parameter=None, parameter_type=None, *, filters=None)
            Menyusun laporan CCTV per sheet shift.

      Method internal:
        - _norm(value) → normalisasi teks.
        - _rows() → ambil seluruh baris operasional.cctv.
        - _sheet_of(row) → ambil _source_sheet.
        - _shift_label(sheet) → ambil shift dari nama sheet.
        - _day_of(sheet) → tanggal dari nama sheet "<DD> S#".
        - _resolve_period(parameter, parameter_type)
        - _apply_filters(rows, filters, period_start, period_end,
                         parameter, parameter_type)
        - _sort_rows(rows, filters)
        - _status_marker(status)
        - _render_sheet_block(sheet, sheet_rows)

FUNGSI MODUL:
  - _parse_day_range(parameter)
      Parse "1-31" atau "1-31|MM-YYYY".

OUTPUT:
  - Header: "LAPORAN CCTV" + periode.
  - Blok per sheet shift dengan baris mobil/supir/produk.

----------------------------------------------------------------
FILE: src/reports/invoice_report.py
----------------------------------------------------------------
FUNGSI:
  - Laporan invoice sesuai logika bisnis invoice.
  - Menampilkan: tanggal, agen, sub agen, kristal, serut,
    jumlah invoice, pembayaran, total, jatuh tempo, status,
    catatan.
  - Mendukung ekspor CSV (string dan file).

KELAS:
  - InvoiceReport
      Konstanta:
        - CSV_HEADERS: 12 kolom tetap untuk CSV.
        - DEFAULT_LOOKAHEAD_DAYS = 30

      Constructor:
        InvoiceReport(service=None, lookahead_days=30)

      Method publik:
        - generate(parameter=None, parameter_type=None, *,
                   sheet_name=None, sub_agent=None, filters=None)
        - due_today()
        - due_soon(days=None)
        - unpaid_list()
        - export_csv(parameter=None, parameter_type=None, *,
                     sheet_name=None, sub_agent=None, filters=None,
                     delimiter=",", only_unpaid=False) -> str
        - export_csv_file(output_path=None, ..., output_dir=None)
            Menulis CSV ke file, return path absolut.

      Method internal:
        - _format_due(value)
        - _is_unpaid(row)
        - _select_sheets(...)
        - _apply_filters(...)
        - _render_row(row)
        - _render_grouped(rows, heading, period_label)
        - _collect(...)
        - _csv_cell(value)
        - _row_to_csv_dict(row)
        - _slugify(value, max_len)
        - _build_export_filename(...)

CATATAN:
  - Service: InvoiceService.
  - Format status: LUNAS / LANCAR / CASH + CPB /
    PERINGATAN (3+ HARI).
  - Catatan otomatis: Lunas / Kurang pembayaran / Lebih pembayaran.

----------------------------------------------------------------
FILE: src/reports/komisi_report.py
----------------------------------------------------------------
FUNGSI:
  - Laporan komisi per sub_agen dari ledger Spreadsheet B.

SUMBER DATA:
  - CommissionService.calculate(sheet_name).
  - Field: tanggal, agen, sub_agen, kristal, serut, harga,
    jumlah, rate, komisi_nominal, komisi_cair, saldo_komisi.

KELAS:
  - KomisiReport
      Konstanta:
        - DISPLAY_LIMIT = MAX_ITEMS
        - MAX_PAGE_SIZE = 100
        - FIELD_WIDTH = 16

      Constructor:
        KomisiReport(service=None)

      Method publik:
        - generate(parameter=None, parameter_type=None, *,
                   filters=None)
        - unpaid_list()
            Komisi dengan saldo > 0.

      Method internal:
        - _norm(value)
        - _to_number(value) → parsing angka dengan suffix
          (rb, juta, miliar, dll).
        - _summary_per_sub_agent(sheet_name) → agregasi per sub_agen.
        - _resolve_period(...)
        - _search_sheets(sheets, filters)
        - _filter_rows(rows, filters, period_start, period_end)
        - _sort_rows(rows, filters)
        - _paginate(rows, filters)
        - _render_filters(filters, period_label)

FUNGSI MODUL:
  - _parse_day_range(parameter)

OUTPUT:
  - Header: "LAPORAN KOMISI" + periode.
  - Blok per sub_agen dengan field a–k (sesuai katalog).

----------------------------------------------------------------
FILE: src/reports/pembayaran_report.py
----------------------------------------------------------------
FUNGSI:
  - Laporan pembayaran dari kolom PEMBAYARAN Spreadsheet B.

SUMBER DATA:
  - BCustomerLedger (ledger B) via PaymentService.
  - Deteksi baris target: baris terakhir yang punya data di
    kolom H (CATATAN JATUH TEMPO).

KELAS:
  - PembayaranReport
      Konstanta:
        - DISPLAY_LIMIT = MAX_ITEMS
        - FIELD_WIDTH = 26

      Constructor:
        PembayaranReport(service=None)

      Method publik:
        - generate(parameter=None, parameter_type=None, *,
                   filters=None)

      Method internal:
        - _list_sheets()
        - _select_sheets(parameter, parameter_type, filters)
        - _find_target_index(rows) → baris target berbasis kolom H.
        - _build_block(sheet) → 5-field pembayaran:
            1. Tanggal
            2. Piutang berjalan sebelum
            3. Jumlah yang dibayarkan
            4. Sisa Piutang
            5. Piutang berjalan
        - _display_pembayaran(raw, numeric) → tanggal atau IDR.

OUTPUT:
  - Header: "LAPORAN PEMBAYARAN" + periode.
  - Blok per sheet dengan 5 field kanonik.

----------------------------------------------------------------
FILE: src/reports/pendapatan.py
----------------------------------------------------------------
FUNGSI:
  - Laporan piutang berbasis PIUTANG BERJALAN dari ledger B.
  - Kelas: PenerimaanReport.

KELAS:
  - PenerimaanReport
      Konstanta:
        - DISPLAY_LIMIT = MAX_ITEMS
        - MAX_PAGE_SIZE = 100
        - FIELD_WIDTH = 16

      Constructor:
        PenerimaanReport(service=None, invoice_report=None)

      Method publik:
        - generate(parameter=None, parameter_type=None, *,
                   filters=None)
        - unpaid_list()
        - due_today()

      Method internal:
        - _norm(value)
        - _to_number(value)
        - _resolve_period(...)
        - _search_sheets(sheets, filters)
        - _filter_rows(rows, filters, period_start, period_end)
        - _sort_rows(rows, filters)
        - _paginate(rows, filters)
        - _render_filters(filters, period_label)
        - _resolve_status(row)
        - _resolve_catatan(row)

FUNGSI MODUL:
  - _parse_day_range(parameter)

OUTPUT:
  - Header: "LAPORAN PIUTANG" + periode.
  - Blok per sheet dengan invoice, piutang berjalan, status,
    catatan, transaksi terakhir.

CATATAN:
  - Menggunakan `ReceivableService` (src/services/pendapatan_service).

----------------------------------------------------------------
FILE: src/reports/pendapatan_report.py
----------------------------------------------------------------
FUNGSI:
  - Alias file untuk `pendapatan.py`.
  - Menyediakan nama `ReceivableReport` dan `PendapatanReport`
    sebagai alias dari `PenerimaanReport`.

EKSPOR:
  - PenerimaanReport (re-ekspor)
  - PendapatanReport = PenerimaanReport
  - ReceivableReport = PenerimaanReport

CATATAN:
  - [FIX C-05] Modul aktual adalah `pendapatan`, bukan
    `penerimaan`.
  - Digunakan oleh route `/receivable` di API.

----------------------------------------------------------------
FILE: src/reports/pengiriman_report.py
----------------------------------------------------------------
FUNGSI:
  - Laporan pengiriman dari blok PENGAMBILAN ES KRISTAL
    Spreadsheet C.

KELAS:
  - DeliveryReport
      Constructor:
        DeliveryReport(service=None)

      Method publik:
        - generate(parameter=None, parameter_type=None, *,
                   filters=None)

      Method internal:
        - _fmt_num(value)
        - _shift_label(sheet)
        - _norm(value)
        - _plate_norm(value)
        - _apply_filters(rows, filters)

ALIAS:
  - PengirimanReport = DeliveryReport

FUNGSI MODUL:
  - _parse_day_range(parameter)

OUTPUT:
  - Header: "LAPORAN PENGIRIMAN" + periode.
  - Blok per sheet shift dengan baris mobil/supir/produk.

CATATAN:
  - Service: DeliveryService.
  - Mendukung filter mobil, supir, produk, shift.

----------------------------------------------------------------
FILE: src/reports/penjualan_report.py
----------------------------------------------------------------
FUNGSI:
  - Laporan penjualan dari tabel `transaksi.penjualan` (PostgreSQL).

KELAS:
  - PenjualanRepository (helper)
      Konstanta: SCHEMA = "transaksi", TABLE = "penjualan".
      Constructor: PenjualanRepository(client=None).
      Method: all() → list[dict].

  - PenjualanReport
      Konstanta:
        - DISPLAY_LIMIT = MAX_ITEMS
        - FIELD_WIDTH = 10
        - COL_* : nama kolom kanonik.

      Constructor:
        PenjualanReport(repository=None)

      Method publik:
        - generate(parameter=None, parameter_type=None, *,
                   filters=None)

      Method internal:
        - _norm(value)
        - _num(value)
        - _row_date(row)
        - _record_key(row, index)
        - _apply_filters(rows, filters)
        - _filter(rows, parameter, parameter_type)
        - _latest(rows, limit)
        - _render_row(row, index)

FUNGSI MODUL:
  - _parse_day_range(parameter)

OUTPUT:
  - Header: "LAPORAN PENJUALAN" + periode.
  - Baris per transaksi (maks 10).

CATATAN:
  - Menggunakan gateway PostgreSQL via get_database_client().

----------------------------------------------------------------
FILE: src/reports/produksi_report.py
----------------------------------------------------------------
FUNGSI:
  - Laporan produksi berbasis blok stok Spreadsheet C.
  - Blok STOK AWAL / PRODUKSI M1–M3 / STOK AKHIR.

KELAS:
  - ProductionReport
      Konstanta:
        - FIELD_WIDTH = 13

      Constructor:
        ProductionReport(service=None)

      Method publik:
        - generate(parameter=None, parameter_type=None, *,
                   filters=None)

      Method internal:
        - _day_selected(sheets, day)
        - _parse_day(value)
        - _fmt_num(value)
        - _norm(value)
        - _nonzero(value)
        - _has_data(product)
        - _apply_filters(products, filters)
        - _product_lines(product)

ALIAS:
  - ProduksiReport = ProductionReport

FUNGSI MODUL:
  - _parse_day_range(parameter)
  - _format_stok_akhir(stok_akhir)
  - _pl(emoji, label, value)

OUTPUT:
  - Header: "LAPORAN PRODUKSI" + periode.
  - Blok per sheet shift dengan baris produk (stok awal, M1-M3,
    total mesin, ambil mobil, diserut, susut, pecah, stok akhir).

CATATAN:
  - Service: ProductionService.
  - Mendukung mode per shift, per produk, dan per periode.

----------------------------------------------------------------
FILE: src/reports/riject_report.py
----------------------------------------------------------------
FUNGSI:
  - Laporan riject (pengembalian es) dari operasional.riject.

SUMBER DATA:
  - Tabel `operasional.riject` via gateway C.
  - Field: tanggal, shift, mobil, supir_kenek, keterangan, rit,
    jam, nama_produk, jumlah, catatan, _source_sheet.

KELAS:
  - RijectReport
      Konstanta:
        - DISPLAY_LIMIT = MAX_ITEMS
        - MAX_PAGE_SIZE = 100

      Constructor:
        RijectReport(client=None)

      Method publik:
        - generate(parameter=None, parameter_type=None, *,
                   filters=None)

      Method internal:
        - _norm(value)
        - _rows() → ambil seluruh baris operasional.riject.
        - _sheet_of(row)
        - _shift_label(sheet)
        - _resolve_period(parameter, parameter_type)
        - _apply_filters(rows, filters, period_start, period_end)
        - _sort_rows(rows, filters)
        - _render_sheet_block(sheet, sheet_rows)

FUNGSI MODUL:
  - _parse_day_range(parameter)

OUTPUT:
  - Header: "LAPORAN RIJECT" + periode.
  - Blok per sheet shift dengan baris mobil/supir/keterangan/
    produk/qty.

================================================================
KONVENSI UMUM
================================================================

1. Setiap report memiliki method utama `generate()` dengan
   signature seragam:
     generate(parameter=None, parameter_type=None, *, filters=None)

2. `parameter_type` yang umum didukung:
     - today
     - yesterday
     - date (DD-MM-YYYY)
     - day (DD)
     - month (MM-YYYY)
     - year (YYYY)
     - last_days (N)
     - range (1-31 atau 1-31|MM-YYYY)
     - latest (N)
     - name

3. `filters` adalah dict opsional, mis.:
     - mobil / nomor_mobil
     - supir / driver
     - produk / nama_product
     - shift
     - mesin
     - status / status_transaksi
     - sub_agent / sub_agen
     - nama_customer / agen / sheet
     - min_piutang / max_piutang
     - min_saldo / max_saldo

4. Output setiap report adalah dict:
     {"status": "SUCCESS" | "INFO", "message": "<teks WhatsApp>"}

5. Jika data kosong:
     {"status": "SUCCESS", "message": empty_state(...)}

6. Format header laporan:
     <EMOJI> *<JUDUL LAPORAN>*
     <EMOJI> <konteks periode>

7. Pemisah tunggal: "──────────" (10 karakter).
8. Semua report mengimpor helper dari `src.ui` untuk emoji,
   separator, format tanggal, format IDR, field_line, dll.

================================================================
HUBUNGAN DENGAN MODUL LAIN
================================================================

  src/reports
      │
      ├── dipanggil oleh:
      │     - src/actions/handlers.py
      │     - src/whatsapp/command_handler.py
      │     - src/services/laporan_service.py (ReportService)
      │
      ├── menggunakan:
      │     - src/services/* (invoice, pembayaran, komisi,
      │       pengiriman, produksi, pendapatan)
      │     - src/adapters/spreadsheet_b
      │     - src/adapters/spreadsheet_c
      │     - src/database/connection (get_database_client)
      │
      └── output diformat dengan:
            - src/formatters/output_formatter
            - src/ui (emojis, response_format)

================================================================
CATATAN UMUM
================================================================

1. Semua report bersifat READ-ONLY.
2. Report tidak mengubah data; hanya membaca dan menyusun teks.
3. Report tidak mengakses database secara langsung kecuali
   penjualan, cctv, dan riject (via gateway C/B).
4. Format output mengikuti katalog `Master Data/format Respon UI/`.
5. Emoji dan separator kanonik bersumber dari `src.ui`.
6. Setiap report memiliki limit tampil (MAX_ITEMS) dan
   menampilkan "... dan N lainnya." jika melebihi.
7. Alias istilah Inggris ↔ Indonesia disediakan:
     DeliveryReport ↔ PengirimanReport
     ProductionReport ↔ ProduksiReport
     PenerimaanReport ↔ PendapatanReport ↔ ReceivableReport

================================================================
SELESAI
================================================================