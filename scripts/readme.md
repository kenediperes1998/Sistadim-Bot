================================================================
TUJUAN
================================================================

Direktori `scripts` menyediakan skrip utilitas (CLI) untuk operasi
SISTADIM yang bersifat di luar runtime FastAPI, antara lain:

  - Audit skema database dan intent pattern.
  - Sinkronisasi Sheets ⇄ PostgreSQL (pull/push/worker).
  - Registrasi infrastruktur sync (outbox, trigger, dll).
  - Migrasi worksheet (intent pattern).
  - Utilitas baca sheet & test gateway.
  - Validasi file database awal.
  - Verifikasi integrasi Gemini + NLU hybrid.

Skrip-skrip ini dijalankan manual (bukan otomatis saat startup
FastAPI) dan umumnya menggunakan konfigurasi dari `.env` /
`env.txt`.

================================================================
STRUKTUR DIREKTORI
================================================================

scripts/
├── __init__.py
├── audit_database_schema.py
├── audit_intent_pattern.py
├── migrate_intent_pattern.py
├── read_sheet.py
├── test_apps_script.py
├── validate_database.py
├── verify_gemini_nlu.py
└── db/
    ├── __init__.py
    ├── 001_init_schema.sql
    ├── 002_security_tables.sql
    ├── 003_transaksi_tables.sql
    ├── 004_operasional_tables.sql
    ├── 005_indexes.sql
    ├── 006_sync_constraints.sql
    ├── 007_sync_infrastructure.sql
    ├── 008_sync_triggers.sql
    ├── 009_sync_columns.sql
    ├── 010_widen_text_columns.sql
    ├── audit_spreadsheet_vs_pg.py
    ├── drive_watch_setup.py
    ├── env.txt
    ├── logic_skema_operasional_database.txt
    ├── logic_skema_security_database.txt
    ├── logic_skema_transaksi_database.txt
    ├── setup_database.sh
    ├── sync_bidirectional.py
    └── sync_worker.py

================================================================
DETAIL FILE — TOP LEVEL
================================================================

----------------------------------------------------------------
FILE: scripts/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `scripts`.
  - Tidak berisi logika bisnis.
  - Memungkinkan skrip dijalankan sebagai module (`python -m
    scripts.<nama>`).

----------------------------------------------------------------
FILE: scripts/audit_database_schema.py
----------------------------------------------------------------
FUNGSI:
  - Audit header fisik worksheet A terhadap runtime schema
    (`DATABASE_SCHEMA` di `src.config.database_schema`).

PENGGUNAAN:
  python scripts/audit_database_schema.py <workbook.xlsx>

ALUR:
  1. Baca semua worksheet dari file Excel.
  2. Bandingkan header aktual dengan `DATABASE_SCHEMA`.
  3. Laporkan:
       [MISSING SHEET]   sheet yang tidak ada di workbook.
       [MISMATCH]        header tidak cocok (missing/extra).
       [UNMAPPED SHEET]  sheet di workbook yang tidak ada di schema.
       [OK]              header sesuai schema.

EXIT CODE:
  - 0 = semua OK.
  - 1 = ada mismatch/missing/unmapped.

----------------------------------------------------------------
FILE: scripts/audit_intent_pattern.py
----------------------------------------------------------------
FUNGSI:
  - Audit header & isi worksheet `dB_intent_pattern`.

PENGGUNAAN:
  python scripts/audit_intent_pattern.py

KELUARAN:
  - HEADERS: header aktual worksheet.
  - TOTAL: jumlah baris.
  - MISSING/EXTRA: dibandingkan dengan EXPECTED (11 kolom).
  - OPERATIONS: distribusi kolom `operation`.
  - SOURCES: distribusi kolom `operation_source`.

KONSTANTA:
  - EXPECTED = [phrase, intent, operation, entity, action,
                confidence, is_correct, frequency,
                operation_source, created_at, updated_at]

----------------------------------------------------------------
FILE: scripts/migrate_intent_pattern.py
----------------------------------------------------------------
FUNGSI:
  - Migrasi worksheet `dB_intent_pattern` ke schema 11 kolom.

PENGGUNAAN:
  python scripts/migrate_intent_pattern.py            (dry-run)
  python scripts/migrate_intent_pattern.py --apply    (terapkan)

ALUR:
  1. Baca header saat ini.
  2. Bandingkan dengan HEADERS target.
  3. Jika sudah sesuai → "OK: schema sudah sesuai."
  4. Jika belum dan tidak --apply → dry-run.
  5. Jika --apply:
       - Simpan seluruh baris existing.
       - Clear worksheet.
       - Tulis header baru.
       - Tulis ulang baris existing (map ke kolom baru).

----------------------------------------------------------------
FILE: scripts/read_sheet.py
----------------------------------------------------------------
FUNGSI:
  - Utilitas CLI untuk membaca isi worksheet melalui gateway.

PENGGUNAAN:
  python scripts/read_sheet.py <entity>

DEFAULT:
  entity = "users"

ALUR:
  - Memanggil `get_database_client().request('READ', entity,
    source='A')`.
  - Cetak setiap baris ke stdout.

----------------------------------------------------------------
FILE: scripts/test_apps_script.py
----------------------------------------------------------------
STATUS: LEGACY / KOMPATIBILITAS
FUNGSI:
  - Test koneksi ke gateway via `apps_script_client.get_client()`.
  - Catatan: Apps Script sudah dimatikan pada arsitektur saat
    ini. File tetap ada untuk kompatibilitas.

PENGGUNAAN:
  python scripts/test_apps_script.py

KELUARAN:
  - Hasil `get_client().health()`.

----------------------------------------------------------------
FILE: scripts/validate_database.py
----------------------------------------------------------------
FUNGSI:
  - Validasi file database awal (Skema_Sistadim_Database.xlsx).

PENGGUNAAN:
  python scripts/validate_database.py [path]

ATURAN VALIDASI:
  1. File harus ada.
  2. Sheet `dB_users` wajib ada.
  3. Sheet `dB_produk` wajib ada.
  4. Header dB_users harus memuat:
       {user_id, username, nama, jabatan, nomor_whatsapp}
  5. dB_users harus KOSONG pada database awal (tidak boleh ada
     seeded user).

KELUARAN:
  - {"ok": True, "sheets": [...], "users": 0} jika valid.
  - Raise ValueError jika ada pelanggaran.

----------------------------------------------------------------
FILE: scripts/verify_gemini_nlu.py
----------------------------------------------------------------
FUNGSI:
  - Verifikasi integrasi Gemini + NLU hybrid (L1–L4) secara
    non-destruktif.
  - Tidak mengubah state Spreadsheet/database.
  - Hanya membaca config dan menjalankan pipeline in-process.
  - Melakukan 1 panggilan minimal ke Gemini API (kecuali
    `--skip-gemini-api`).

PENGGUNAAN:
  python scripts/verify_gemini_nlu.py
  python scripts/verify_gemini_nlu.py --skip-gemini-api
  python scripts/verify_gemini_nlu.py --verbose

ALUR PEMERIKSAAN:
  1. Konfigurasi Gemini & OpenClaw.
  2. Instantiate GeminiClient.
  3. Instantiate GeminiNLU (L4 wrapper).
  4. Smoke test NLUPipeline L1–L3 (offline, deterministik):
       "halo", "laporan produksi hari ini", "prodksi kmrn",
       "berapa piutang KAMAL", "daftar produk".
  5. Uji L4 Gemini (1 panggilan API, kecuali --skip).
  6. Snapshot metrics NLU in-process.
  7. Verifikasi route OpenClaw in-process via TestClient.

KELUARAN:
  - Status per bagian dengan prefix [ OK ] / [WARN] / [FAIL].

================================================================
SUBDIREKTORI: scripts/db
================================================================

----------------------------------------------------------------
FILE: scripts/db/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `scripts.db`.

----------------------------------------------------------------
FILE: scripts/db/env.txt
----------------------------------------------------------------
FUNGSI:
  - Contoh konfigurasi database untuk skrip db.
  - Berisi: DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD,
    DB_POOL_SIZE, DB_MAX_OVERFLOW, DB_ECHO,
    DB_RO_USER, DB_RO_PASSWORD,
    DATABASE_URL (DSN FastAPI).

CATATAN:
  - Sync engine canonical tidak memakai variabel di file ini;
    sync engine memakai `PG_DSN` (lihat env.txt root).

----------------------------------------------------------------
FILE: scripts/db/001_init_schema.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat schema dasar:
      security, transaksi, operasional.

----------------------------------------------------------------
FILE: scripts/db/002_security_tables.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat seluruh tabel schema `security.*` yang mencerminkan
    worksheet A (1 sheet = 1 tabel).
  - Menambahkan kolom bantu sync (_sync_updated_at, _sync_hash,
    _sync_origin).
  - Menambahkan CHECK constraint status user (AKTIF/NONAKTIF/
    LOCKED/dll).
  - Menambahkan PK surrogat `_pattern_id BIGSERIAL` untuk
    intent_pattern dan UNIQUE (phrase, intent).

CATATAN:
  - Seluruh kolom timestamp memakai TIMESTAMPTZ.
  - Blok DO idempotent untuk PK dan UNIQUE.

----------------------------------------------------------------
FILE: scripts/db/003_transaksi_tables.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat 6 tabel schema `transaksi.*` (penjualan, piutang,
    invoice, pembayaran, pendapatan, komisi).
  - Menambahkan kolom `_source_sheet` untuk traceability.
  - Menambahkan `_row_id BIGSERIAL` sebagai PK surrogat.
  - Menambahkan index (agen, _row_id) dan (_source_sheet).

----------------------------------------------------------------
FILE: scripts/db/004_operasional_tables.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat 4 tabel schema `operasional.*` (produksi, cctv,
    pengiriman, riject).
  - Menambahkan kolom `_source_sheet` dan `_row_id BIGSERIAL`.
  - [AUDIT-FIX SQL-06] Kolom `riject.jam` diubah ke TEXT (mendukung
    format "HH:MM").

----------------------------------------------------------------
FILE: scripts/db/005_indexes.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat seluruh index untuk schema security, transaksi,
    dan operasional.
  - Index untuk kolom: username, nomor_whatsapp, role_id,
    tanggal, agen, mobil, produk, dll.

----------------------------------------------------------------
FILE: scripts/db/006_sync_constraints.sql
----------------------------------------------------------------
FUNGSI:
  - Menyesuaikan UNIQUE constraint untuk kebutuhan sync.
  - Menghapus UNIQUE lama yang bermasalah
    (aq_penjualan_key, aq_piutang_key, dst.).
  - [AUDIT-FIX SQL-02] UNIQUE cctv memakai _source_sheet.
  - Menambahkan kolom bantu sync (_sync_updated_at, _sync_hash)
    untuk tabel transaksi & operasional.
  - Menggunakan DO block idempotent.

----------------------------------------------------------------
FILE: scripts/db/007_sync_infrastructure.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat schema `sync`.
  - Membuat tabel:
      sync.table_keys
      sync.outbox
      sync.processed_keys
      sync.sheet_state
      sync.conflict_log
  - Membuat view `sync.metrics`.

----------------------------------------------------------------
FILE: scripts/db/008_sync_triggers.sql
----------------------------------------------------------------
FUNGSI:
  - Mendefinisikan trigger generik untuk mengisi `sync.outbox`
    setiap INSERT/UPDATE/DELETE pada tabel yang terdaftar di
    `sync.table_keys`.
  - Anti-loop: trigger NO-OP bila `sync.origin = 'SHEETS'`.
  - NO-OP bila tabel read_only = TRUE.
  - [AUDIT-FIX SQL-04] Menetapkan read_only=FALSE untuk tabel A
    yang ditulis API (users, user_role, audit_log, request,
    output, chat_log).

----------------------------------------------------------------
FILE: scripts/db/009_sync_columns.sql
----------------------------------------------------------------
FUNGSI:
  - Melengkapi kolom bantu sync (_sync_updated_at, _sync_hash,
    _sync_origin) untuk seluruh tabel target.
  - Sebagian besar bersifat safety net (idempotent) karena 002
    dan 006 sudah menambah kolom tersebut.

----------------------------------------------------------------
FILE: scripts/db/010_widen_text_columns.sql
----------------------------------------------------------------
FUNGSI:
  - Memperlebar kolom VARCHAR yang menyimpan request_id /
    message_id agar tidak overflow saat sync dari Spreadsheet A.
  - Tabel: security.request, security.output, security.chat_log,
    security.audit_log.

----------------------------------------------------------------
FILE: scripts/db/audit_spreadsheet_vs_pg.py
----------------------------------------------------------------
FUNGSI:
  - Audit lengkap: bandingkan isi Spreadsheet A/B/C dengan
    PostgreSQL.

PENGGUNAAN:
  python -m scripts.db.audit_spreadsheet_vs_pg
  python -m scripts.db.audit_spreadsheet_vs_pg --source A
  python -m scripts.db.audit_spreadsheet_vs_pg --source B --verbose
  python -m scripts.db.audit_spreadsheet_vs_pg --source all -v

CAKUPAN:
  - Source A: header + jumlah baris efektif per sheet dB_*.
  - Source B: transform per agen, bandingkan per tabel target
    (penjualan, piutang, invoice, pembayaran, pendapatan,
    komisi). Cross-check konsistensi antar tabel.
  - Source C: transform per shift, bandingkan per tabel target
    (produksi, cctv, pengiriman, riject). Tab yang bukan pola
    "<DD> S#" di-skip dan dilaporkan.

EXIT CODE:
  - 0 = semua OK.
  - 1 = ada BEDA.
  - 2 = error fatal (kredensial hilang, dsb.).

KELAS:
  - AuditRow (dataclass, frozen)
      Fields: source, scope, expected, actual, status, detail.

FUNGSI UTAMA:
  - audit_a(client, verbose)
  - audit_b(client, verbose)
  - audit_c(client, verbose)
  - _print_section(title, rows) -> int
  - main(argv) -> int

----------------------------------------------------------------
FILE: scripts/db/drive_watch_setup.py
----------------------------------------------------------------
FUNGSI:
  - Registrasi tabel sync + trigger outbox (idempotent).
  - Menjalankan 007_sync_infrastructure.sql dan
    008_sync_triggers.sql.

PENGGUNAAN:
  python scripts/db/drive_watch_setup.py

ALUR:
  1. Baca setiap file SQL.
  2. Pisahkan statement by `;` di level top-level (abaikan di
     dalam $$...$$).
  3. Eksekusi tiap statement dalam satu transaksi.

----------------------------------------------------------------
FILE: scripts/db/logic_skema_operasional_database.txt
----------------------------------------------------------------
FUNGSI:
  - Dokumen SQL (`006_business_logic.sql`) yang mendefinisikan
    CHECK constraint, UNIQUE, dan FUNCTION murni untuk schema
    operasional & transaksi.
  - Berisi COMMENT untuk dokumentasi tabel.

----------------------------------------------------------------
FILE: scripts/db/logic_skema_security_database.txt
----------------------------------------------------------------
FUNGSI:
  - Dokumen business logic schema `security` (dB_users, dB_role,
    dB_permission, dB_user_role, dB_user_scope, dB_setting,
    dB_reference, dB_request, dB_output, dB_chat_log,
    dB_audit_log, dB_intent_pattern, dll.).
  - Sumber logic dari codebase Python.
  - Mencakup autentikasi, otorisasi, RBAC, scope, registrasi,
    approval, audit fail-closed, cache identity, middleware.

----------------------------------------------------------------
FILE: scripts/db/logic_skema_transaksi_database.txt
----------------------------------------------------------------
FUNGSI:
  - Dokumen business logic schema `transaksi` (penjualan,
    piutang, invoice, pembayaran, pendapatan, komisi).
  - Mencakup:
      * Ledger B sebagai sumber kebenaran.
      * Perhitungan nilai transaksi.
      * Invoice batching 7 transaksi.
      * Piutang berjalan.
      * Laporan invoice (10-field).
      * Laporan pembayaran (5-field).
      * Komisi tiered (BASE=750, AMBIL≥10.500, KIRIM≥12.000).
      * Status pendapatan.
      * Constraint & trigger PostgreSQL.
      * API endpoint mapping.

----------------------------------------------------------------
FILE: scripts/db/setup_database.sh
----------------------------------------------------------------
FUNGSI:
  - Shell script untuk setup database PostgreSQL awal
    (menjalankan skrip SQL berurutan).
  - (Isi script tidak disertakan dalam cuplikan; hanya
    keberadaannya tercatat di struktur proyek.)

----------------------------------------------------------------
FILE: scripts/db/sync_bidirectional.py
----------------------------------------------------------------
FUNGSI:
  - Entry point CLI sinkronisasi Google Sheets ⇄ PostgreSQL.

PENGGUNAAN:
  python -m scripts.db.sync_bidirectional --pull-only
  python -m scripts.db.sync_bidirectional --push-only
  python -m scripts.db.sync_bidirectional --full
  python -m scripts.db.sync_bidirectional --tab dB_users
  python -m scripts.db.sync_bidirectional --list-tabs

CAKUPAN:
  - PULL A/B/C melalui `UpsertEngine.pull_source()`.
  - PUSH hanya untuk source A (tabel non read-only).
  - B/C tidak dipush karena semua read_only=TRUE.

FUNGSI UTAMA:
  - _build_clients() -> dict[str, SheetsClient]
  - _build_upsert_engine(clients) -> UpsertEngine
  - _parse_args(argv) -> Namespace
  - _cmd_list_tabs() -> int
  - _cmd_pull(clients) -> int
  - _cmd_push(clients) -> int
  - _cmd_tab(clients, tab) -> int
  - main(argv) -> int

CATATAN:
  - Skrip ini WAJIB dijalankan sebagai module (`-m`) agar paket
    `src` di root project dapat diimpor tanpa PYTHONPATH.

----------------------------------------------------------------
FILE: scripts/db/sync_worker.py
----------------------------------------------------------------
FUNGSI:
  - Entry point worker sinkronisasi (loop daemon).

PENGGUNAAN:
  python scripts/db/sync_worker.py             # foreground
  python scripts/db/sync_worker.py --once      # satu kali tick
  python scripts/db/sync_worker.py --snapshot  # cetak metrics
  python scripts/db/sync_worker.py --conflicts N

ALUR:
  1. Validasi kredensial.
  2. Bangun SheetsClient per source.
  3. Bangun SyncWorker dengan engine + clients.
  4. Mode:
       --once       → satu kali `_tick()`.
       --snapshot   → cetak metrics (`SyncMonitor.snapshot()`).
       --conflicts N → cetak N konflik terbaru.
       default      → `run_forever()`.

FUNGSI UTAMA:
  - _build_worker() -> SyncWorker
  - main(argv) -> int

================================================================
CATATAN UMUM
================================================================

1. Skrip di direktori ini dijalankan manual (CLI), bukan bagian
   dari startup FastAPI.
2. Sebagian besar skrip menggunakan konfigurasi dari `.env`
   (root project) atau `env.txt` (scripts/db).
3. Skrip sinkronisasi WAJIB dijalankan sebagai module (`python -m
   scripts.db.<nama>`) agar paket `src` dapat diimpor.
4. Skrip audit bersifat read-only; tidak mengubah data.
5. Skrip migrasi (intent_pattern) memerlukan `--apply` untuk
   benar-benar menulis perubahan.
6. File `logic_skema_*.txt` adalah dokumen business logic yang
   dapat dijalankan sebagai SQL (untuk constraint & function)
   maupun dibaca sebagai referensi.
7. Skrip `verify_gemini_nlu.py` bersifat non-destruktif kecuali
   1 panggilan minimal ke Gemini API (dapat di-skip).

================================================================
SELESAI
================================================================