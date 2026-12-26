================================================================
TUJUAN — SRC/ADAPTERS
================================================================

Direktori `src/adapters` menyediakan lapisan adaptor data untuk
mengakses sumber data A/B/C pada arsitektur SISTADIM.

Sejak migrasi ke PostgreSQL, adaptor ini TIDAK LAGI memanggil
Google Sheets secara langsung. Seluruh data dibaca dari PostgreSQL
melalui engine `pg_engine` atau gateway internal.

Adaptor tetap mempertahankan nama kelas, konstanta, dan antarmuka
publik yang sama seperti versi berbasis Sheets sebelumnya, sehingga
service, report, dan repository lama tidak perlu diubah.

Pemetaan sumber data:
  - Spreadsheet A → schema `security.*` (1 sheet = 1 tabel)
  - Spreadsheet B → schema `transaksi.*` (N sheet agen → 6 tabel)
  - Spreadsheet C → schema `operasional.*` (N sheet shift → 4 tabel)

================================================================
STRUKTUR DIREKTORI
================================================================

src/adapters/
├── __init__.py
├── spreadsheet_a/
│   ├── __init__.py
│   └── control.py
├── spreadsheet_b/
│   ├── __init__.py
│   └── transaksi.py
└── spreadsheet_c/
    ├── __init__.py
    └── operasional.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/adapters/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.adapters`.
  - Tidak berisi logika bisnis.

----------------------------------------------------------------
FILE: src/adapters/spreadsheet_a/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.adapters.spreadsheet_a`.
  - Tidak berisi logika bisnis.

----------------------------------------------------------------
FILE: src/adapters/spreadsheet_a/control.py
----------------------------------------------------------------
FUNGSI:
  - Adaptor untuk worksheet kontrol/master/RBAC pada Spreadsheet A.
  - Digunakan untuk mengakses tabel seperti dB_users, dB_role,
    dB_permission, dB_user_scope, dB_setting, dll.

KELAS:
  - AControlAdapter
      Constructor:
        AControlAdapter(worksheet, id_column=None, client=None)

      Method:
        - headers() → list nama kolom worksheet.
        - all() → seluruh baris sebagai list of dict.
        - find(filters) → baris yang cocok dengan filter.
        - create(data) → tambah baris baru.
        - update(record_id, data) → ubah baris berdasarkan id.
        - delete(record_id) → hapus baris berdasarkan id.

CATATAN:
  - Menggunakan `GoogleSheetsRepository` dengan `source="A"`.
  - Meskipun nama kelas dan metode masih bernuansa Spreadsheet,
    operasi baca/tulis sekarang diarahkan ke PostgreSQL melalui
    gateway internal.

----------------------------------------------------------------
FILE: src/adapters/spreadsheet_b/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Re-export seluruh simbol publik dari `transaksi.py`.
  - Menjaga kompatibilitas impor lama yang mengimpor langsung
    dari `src.adapters.spreadsheet_b`.

SIMBOL YANG DIEKSPOR:
  AGENT_SHEETS, CIPONDOH_SUB_AGENTS, HEADER_ALIASES,
  LedgerRow, BSheetDiscovery, BCustomerLedger,
  BInvoiceLedgerAdapter, BPaymentLedgerAdapter,
  BCommissionLedgerAdapter, BSalesLedgerAdapter,
  norm, exact_text, dec, pick, row_total,
  write_row, require_header.

----------------------------------------------------------------
FILE: src/adapters/spreadsheet_b/transaksi.py
----------------------------------------------------------------
FUNGSI:
  - Adaptor PostgreSQL-native untuk ledger komersial Spreadsheet B.
  - Menggantikan klien Google Sheets dengan query langsung ke
    schema `transaksi.*` melalui `_PGBridge`.
  - Mempertahankan antarmuka publik yang identik dengan versi lama.

KONSTANTA:
  - AGENT_SHEETS
      Tuple nama agen standar (untuk kompatibilitas).
  - CIPONDOH_SUB_AGENTS
      Tuple sub-agen khusus CIPONDOH GROUP.
  - HEADER_ALIASES
      Mapping alias header Spreadsheet B ke nama kanonik.

UTILITAS:
  - norm(s) → normalisasi teks: uppercase, spasi tunggal.
  - exact_text(s) → string strip.
  - dec(v) → konversi nilai ke Decimal (mendukung format Rp, koma, titik).
  - pick(row, key, default) → ambil nilai dari dict berdasarkan alias.
  - row_total(row) → total nilai transaksi (quantity atau harga*qty).
  - write_row(client, sheet, row_number, fields) → update baris.
  - require_header(client, sheet, target) → cari nama kolom target.

KELAS INTERNAL:
  - _PGBridge
      Shim BaseGateway.request() → SQL langsung ke PostgreSQL.
      Operasi yang didukung:
        LIST_SHEETS, HEADERS, READ, READ_MANY, UPDATE_ROW.
      Menyediakan method:
        - _list_sheets()
        - _read(sheet, filters)
        - _read_many(worksheets, filters)
        - _update_row(sheet, row_number, data)

DATACLASS:
  - LedgerRow
      Representasi satu baris ledger.
      Atribut: sheet, row_number, data.
      Properti: record_id → "<sheet>:<row_number>", agent, sub_agent.

KELAS UTAMA:
  - BSheetDiscovery
      Menemukan daftar sheet/agen.
      Method: sheets(), validate_agent(), resolve_agent(),
              discover_sub_agents(), sub_agents().

  - BCustomerLedger
      Membaca baris ledger per sheet.
      Method: headers(), rows(), filter_sub_agent(),
              get_by_record_id().

  - BInvoiceLedgerAdapter
      Adaptor invoice dengan deteksi cycle dari kolom H.
      Method: list_sheets(), parse_record_id(), make_record_id(),
              detect_cycle_from_rows(), rows(), batches(),
              batches_from_rows(), all_rows(), all_batches(),
              update_row().

  - BPaymentLedgerAdapter
      Adaptor pembayaran.
      Method: rows(), payments(), parse_record_id(),
              get_row(), update_row(), total().

  - BCommissionLedgerAdapter
      Adaptor komisi dengan perhitungan rate tiered.
      Konstanta: BASE=750, AMBIL_THRESHOLD=10500,
                 KIRIM_THRESHOLD=12000.
      Method: calculate_rate(), calculate_nominal(),
              calculate_row(), rows(), calculate(),
              parse_record_id(), get_row(), update_row().

  - BSalesLedgerAdapter
      Adaptor penjualan (turunan BPaymentLedgerAdapter).
      Method: transactions().

CATATAN PENTING:
  - record_id = "<agen>:<_row_id>" dengan _row_id BIGSERIAL.
  - _PGBridge._read menggunakan subquery agregasi untuk PEMBAYARAN
    dan komisi per (tanggal, agen, sub_agen) agar tidak menduplikasi
    baris piutang.
  - _PGBridge._update_row untuk PEMBAYARAN/KOMISI di-anchor ke
    _row_id piutang.

----------------------------------------------------------------
FILE: src/adapters/spreadsheet_c/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Re-export seluruh simbol publik dari `operasional.py`.
  - Menjaga kompatibilitas impor lama.

SIMBOL YANG DIEKSPOR:
  SECTION_LABELS, COperationalAdapter, CLoadingAdapter,
  CProductionAdapter, CStockReconciliationAdapter,
  CDeliveryAdapter, CReturnAdapter.

----------------------------------------------------------------
FILE: src/adapters/spreadsheet_c/operasional.py
----------------------------------------------------------------
FUNGSI:
  - Adaptor PostgreSQL-native untuk data operasional Spreadsheet C.
  - Menggantikan klien Google Sheets dengan query langsung ke
    schema `operasional.*` melalui `_PGCBridge`.
  - Mempertahankan antarmuka publik yang identik dengan versi lama.

KONSTANTA:
  - SECTION_LABELS
      Tuple label blok: "STOK AWAL", "PENGAMBILAN ES KRISTAL",
      "PENGEMBALIAN ES", "KONDISI VOL AIR".
  - _STOP_FIRST_CELLS
      Set sel yang menandai batas blok.

UTILITAS:
  - _norm(s) → normalisasi teks.
  - _num(v) → konversi nilai ke float.
  - _cell(row, col) → ambil sel dari list baris.

KELAS INTERNAL:
  - _PGCBridge
      Shim BaseGateway.request() → SQL langsung ke PostgreSQL.
      Operasi: LIST_SHEETS, READ, HEADERS.
      Method: _list_source_sheets(), _column_names(), _read_produksi().

KELAS UTAMA:
  - COperationalAdapter
      Base adapter untuk operasional.
      Method: sheets(), get_sheet(date, shift), read(sheet_name),
              headers(sheet_name).

  - CProductionAdapter
      Adaptor produksi dan rekonsiliasi stok.
      Method: get_reconciliation_for_sheet(sheet),
              get_reconciliation(date, shift),
              get_production_for_sheet(sheet),
              get_production(date, shift).

  - CStockReconciliationAdapter
      Alias dari CProductionAdapter.

  - CLoadingAdapter
      Adaptor pemuatan/pengiriman.
      Method: get_loading_for_sheet(sheet),
              get_loading(date, shift).

  - CDeliveryAdapter
      Adaptor delivery (turunan CLoadingAdapter).
      Method: get_delivery(date, shift),
              get_delivery_for_sheet(sheet).

  - CReturnAdapter
      Adaptor pengembalian es (riject).
      Method: get_returns(date, shift).

CATATAN PENTING:
  - Nama sheet "<DD> <SHIFT>" dicari dengan:
      COALESCE(_source_sheet, TO_CHAR(tanggal,'DD') || ' ' || shift)
  - Data dibaca dari tabel operasional.produksi, operasional.pengiriman,
    operasional.riject, operasional.cctv.

================================================================
CATATAN UMUM
================================================================

1. Seluruh adaptor sekarang PostgreSQL-native.
2. Google Sheets hanya diakses oleh modul sinkronisasi (`src/sync/*`).
3. Antarmuka publik dipertahankan agar service/report lama tetap berfungsi.
4. Perubahan pada skema fisik PostgreSQL harus disertai penyesuaian
   query di dalam adaptor.
5. Untuk operasi tulis, adaptor B/C hanya mengizinkan update pada
   kolom input manual tertentu (mis. PEMBAYARAN, Komisi Cair,
   JATUH TEMPO) melalui `_PGBridge._update_row`.
6. Adaptor A menggunakan `GoogleSheetsRepository` yang sekarang
   diarahkan ke PostgreSQL melalui gateway.

================================================================
SELESAI
================================================================