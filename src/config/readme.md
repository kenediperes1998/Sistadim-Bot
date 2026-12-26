================================================================
README — SRC/CONFIG
================================================================

TUJUAN
------
Direktori `src/config` menyediakan seluruh konfigurasi runtime,
konstanta global, dan registry skema untuk aplikasi SISTADIM.

Modul di dalamnya menjadi sumber kebenaran (single source of truth)
untuk:
  - Konfigurasi aplikasi (env var, DSN, kredensial, dsb.).
  - Konstanta perintah, report, dan worksheet.
  - Skema fisik database (A/B/C).
  - Pemetaan entity → sumber spreadsheet (A/B/C).

Seluruh modul di direktori ini murni konfigurasi/konstanta.
Tidak ada logika bisnis, tidak ada eksekusi transaksi.

================================================================
STRUKTUR DIREKTORI
================================================================

src/config/
├── __init__.py
├── constants.py
├── database_schema.py
├── settings.py
└── source_routing.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/config/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.config`.
  - Tidak berisi logika bisnis.

----------------------------------------------------------------
FILE: src/config/settings.py
----------------------------------------------------------------
FUNGSI:
  - Membaca seluruh konfigurasi aplikasi dari environment variable
    (via python-dotenv) dan menyediakannya sebagai objek `settings`.
  - Melakukan validasi fail-fast untuk konfigurasi wajib.

KELAS:
  - Settings (dataclass, frozen)
      Atribut utama:
        Aplikasi:
          - app_name
          - app_env
          - app_debug

        Database:
          - pg_dsn (single source of truth PostgreSQL)

        Google Sheets API v4 (service account):
          - google_service_account_file
          - google_sheets_api_read_timeout
          - google_sheets_api_write_timeout
          - read_many_scan_budget_ms
          - invoice_scan_sheet_batch_size
          - bc_product_discovery
          - product_catalog_ttl_seconds

        OpenWA:
          - openwa_base_url
          - openwa_api_key
          - openwa_session_id
          - openwa_webhook_secret
          - openwa_webhook_url
          - openwa_timeout

        OpenClaw:
          - openclaw_shared_secret
          - openclaw_structured_actions_enabled
          - openclaw_primary_nlu_enabled
          - legacy_intent_fallback_enabled

        Gemini:
          - gemini_api_key
          - gemini_model
          - gemini_timeout

        Redis:
          - redis_enabled
          - redis_url
          - redis_password
          - redis_default_ttl
          - redis_key_prefix
          - redis_domains
          - redis_max_latency_ms
          - redis_circuit_threshold
          - redis_circuit_cooldown

        Auth/Session:
          - session_ttl_seconds
          - max_login_failed
          - session_timeout_minutes
          - jwt_secret
          - jwt_algorithm
          - jwt_expire_minutes
          - lock_duration_minutes
          - self_register_requires_approval

        ERP:
          - invoice_batch_size
          - timezone
          - c_write_contract_enabled

VARIABEL MODUL:
  - pg_dsn (str): versi singleton DSN PostgreSQL.
  - settings (Settings): instance konfigurasi.

FUNGSI INTERNAL:
  - _validate_service_account_file() -> Path
      Memvalidasi keberadaan file kredensial service account.
      Fail-fast jika tidak ada atau tidak bisa dibaca.
  - _int(name, default) -> int
      Helper parse env var integer.

VALIDASI FAIL-FAST:
  - JWT_SECRET_KEY wajib diisi.
  - JWT_SECRET_KEY minimal 32 karakter.
  - JWT_ALGORITHM harus HS256.
  - GOOGLE_SERVICE_ACCOUNT_FILE harus ada dan bisa dibaca.

CATATAN:
  - `pg_dsn` menjadi satu-satunya sumber DSN untuk
    `src/database/connection.py` dan `src/sync/config.py`.
  - Prioritas: PG_DSN → SYNC_PG_DSN → default.

----------------------------------------------------------------
FILE: src/config/constants.py
----------------------------------------------------------------
FUNGSI:
  - Konstanta global untuk SISTADIM: perintah, tipe report,
    dan pemetaan worksheet.

KONSTANTA:
  - SUPPORTED_COMMANDS
      Tuple perintah yang dikenali langsung:
        - laporan penjualan
        - laporan pengiriman
        - laporan produksi
        - laporan piutang
        - laporan pembayaran
        - list belum pembayaran
        - invoice jatuh tempo
        - invoice report

  - REPORT_COMMAND_TYPES
      Mapping perintah → tipe report:
        laporan penjualan   → penjualan
        laporan pengiriman  → delivery
        laporan produksi    → production
        laporan piutang     → receivable
        laporan pembayaran  → pembayaran
        list belum pembayaran → unpaid
        invoice jatuh tempo → due_today
        invoice report      → invoice

  - WORKSHEETS
      Mapping logical name → nama worksheet Spreadsheet A.
      Contoh:
        users → dB_users
        role → dB_role
        permission → dB_permission
        user_scope → dB_user_scope
        intent_pattern → dB_intent_pattern
        dst.
      Untuk entity B/C, nilainya `None` karena tidak ada
      worksheet fisik (B/C adalah ledger/operational).

  - SPREADSHEET_SOURCES
      Mapping source code (A/B/C) → spreadsheet ID.

  - DEFAULT_SESSION_TTL (3600)
  - DEFAULT_HTTP_TIMEOUT (30)
  - DEFAULT_REGISTRATION_ROLES
      Daftar 10 role default beserta role_id dan full_access:
        ROLE001 OWNER (full_access=1)
        ROLE002 ADMIN CCTV
        ROLE003 ADMIN Finance
        ROLE004 ADMIN Operasional
        ROLE005 Developer (IT) (full_access=1)
        ROLE006 Ketua Produksi
        ROLE007 Driver
        ROLE008 Supervisor Produksi
        ROLE009 Accounting
        ROLE010 Finance

FUNGSI:
  - validate_worksheets() -> bool
      Memeriksa seluruh key wajib ada di WORKSHEETS.
      Raise KeyError jika ada yang hilang.

CATATAN:
  - Modul ini murni data; tidak melakukan I/O.
  - Digunakan oleh banyak modul untuk memetakan entity ke
    worksheet atau perintah ke tipe report.

----------------------------------------------------------------
FILE: src/config/database_schema.py
----------------------------------------------------------------
FUNGSI:
  - Registry skema fisik untuk Spreadsheet A dan kontrak adaptor
    B/C.
  - B dan C sengaja tidak direpresentasikan sebagai worksheet
    dB_* fiktif.

KONSTANTA:
  - A_SCHEMA (dict)
      Mapping nama worksheet A → list nama kolom.
      Contoh:
        dB_users → [user_id, username, nama, jabatan,
                    nomor_whatsapp, role_id, status,
                    password_hash, last_login_at,
                    failed_login_count, locked_until,
                    scope_required, email, tanggal_masuk,
                    tanggal_keluar, catatan, created_at,
                    updated_at]
        dB_role → [...]
        dB_permission → [...]
        dB_role_permission → [...]
        dB_user_scope → [...]
        dB_request → [...]
        dB_output → [...]
        dB_chat_log → [...]
        dB_setting → [...]
        dB_reference → [...]
        dB_action_matrix → [...]
        dB_api_action → [...]
        dB_user_role → [...]
        dB_security_model → [...]
        dB_import_mapping → [...]
        dB_data_dictionary → [...]
        dB_intent_pattern → [...]
        dB_constraint → [...]
        dB_source_registry → [...]

  - SOURCE_REGISTRY (list[dict])
      Daftar baris untuk dB_source_registry:
        source_code, domain, logical_name, physical_source,
        adapter, write_policy, notes, status.
      Menjelaskan di mana entitas/proses tersimpan:
        A → master/security/log.
        B → ledger komersial.
        C → transaksi operasional.

  - ADAPTER_SCHEMA
      Mapping entity → (source, adapter_name):
        invoice → (B, BInvoiceLedgerAdapter)
        pembayaran → (B, BPaymentLedgerAdapter)
        komisi → (B, BCommissionLedgerAdapter)
        penjualan → (B, BSalesLedgerAdapter)
        pengiriman → (C, CDeliveryAdapter)
        produksi → (C, CProductionAdapter)
        stok → (C, CStockReconciliationAdapter)
        pemuatan → (C, CLoadingAdapter)
        retur → (C, CReturnAdapter)

  - DATABASE_SCHEMA
      Alias dari A_SCHEMA (untuk kompatibilitas).

  - DATABASE_SCHEMA_REQUIRED
      Alias dari A_SCHEMA (untuk kompatibilitas).

CATATAN:
  - Modul ini digunakan oleh skrip audit dan repository untuk
    memvalidasi header worksheet A.
  - Untuk B/C, gunakan `src/sync/mapping.py` dan adaptor.

----------------------------------------------------------------
FILE: src/config/source_routing.py
----------------------------------------------------------------
FUNGSI:
  - Pemetaan entity → sumber spreadsheet (A/B/C) dan ID spreadsheet.
  - Menyediakan fungsi routing dan validasi ID.

KONSTANTA:
  - SPREADSHEET_IDS
      Mapping source ("A", "B", "C") → spreadsheet ID dari env:
        SPREADSHEET_A_ID
        SPREADSHEET_B_ID
        SPREADSHEET_C_ID

  - ENTITY_SOURCE
      Mapping entity → source code:
        user/users/role/permission/role_permission/user_role/
        user_scope/request/output/chat_log/audit_log/setting/
        reference/action_matrix/api_action/security_model/
        import_mapping/data_dictionary/intent_pattern/constraint/
        source_registry → "A"
        customer/product/produk/penjualan/invoice/payment/
        pembayaran/receivable/commission/komisi → "B"
        production/produksi/delivery/pengiriman/loading/pemuatan/
        stock/stok/return/retur/reject/riject → "C"

  - ALIASES
      Mapping nama alias → nama entity canonical:
        users → user
        produk → product
        pembayaran → payment
        komisi → commission
        produksi → production
        pengiriman → delivery
        pemuatan → loading
        stok → stock
        retur → return
        riject → reject

DATACLASS:
  - SourceRoute (frozen)
      Atribut: source, spreadsheet_id, worksheet.

FUNGSI:
  - normalize_entity(entity) -> str
      Normalisasi nama entity menggunakan ALIASES.
  - source_for_entity(entity) -> str
      Mengembalikan source code "A"/"B"/"C" untuk entity.
      Raise KeyError jika entity tidak dikenali.
  - spreadsheet_id_for_source(source) -> str
      Mengembalikan spreadsheet ID untuk source.
      Raise RuntimeError jika belum dikonfigurasi.
  - route(entity, worksheet=None) -> SourceRoute
      Membangun SourceRoute dari entity + source.
  - validate_spreadsheet_id(source, spreadsheet_id) -> str
      Memvalidasi spreadsheet_id terhadap allowlist sebelum
      dikirim ke gateway.
      Raise RuntimeError jika source tidak dikenal, allowlist
      kosong, atau ID tidak cocok.

CATATAN:
  - Routing ini dijalankan sebelum request ke gateway untuk
    mencegah pengiriman ke spreadsheet yang salah.
  - Digunakan oleh gateway/service/repository untuk menentukan
    tujuan operasi baca/tulis.

================================================================
CATATAN UMUM
================================================================

1. Direktori `src/config` adalah satu-satunya tempat konfigurasi
   runtime dan konstanta global disimpan.
2. `settings.py` memuat seluruh env var dan memvalidasi konfigurasi
   wajib (fail-fast) saat startup.
3. `constants.py` menyimpan konstanta domain (perintah, worksheet,
   role default).
4. `database_schema.py` menyimpan skema fisik A dan registry
   sumber B/C.
5. `source_routing.py` memetakan entity ke source spreadsheet
   (A/B/C) dan memvalidasi ID sebelum dikirim ke gateway.
6. Tidak ada modul di direktori ini yang mengeksekusi bisnis atau
   menyentuh database secara langsung.

================================================================
SELESAI
================================================================