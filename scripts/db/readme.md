================================================================
TUJUAN
================================================================

Direktori `scripts/db` menyediakan seluruh skrip database untuk
SITADIM:

  - Skrip SQL migrasi & inisialisasi skema PostgreSQL.
  - Skrip sinkronisasi Sheets ⇄ PostgreSQL (pull/push/worker).
  - Skrip audit perbandingan Spreadsheet vs PostgreSQL.
  - Registrasi infrastruktur sync (outbox, trigger).
  - Dokumen business logic (schema security, transaksi,
    operasional).
  - Konfigurasi contoh database (`env.txt`).

Skrip dijalankan manual dari root project, umumnya dengan
`python -m scripts.db.<nama>` agar paket `src` dapat diimpor
tanpa PYTHONPATH.

================================================================
STRUKTUR DIREKTORI
================================================================

scripts/db/
├── __init__.py
├── env.txt
├── setup_database.sh
│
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
│
├── audit_spreadsheet_vs_pg.py
├── drive_watch_setup.py
├── sync_bidirectional.py
└── sync_worker.py

================================================================
SKRIP SQL — MIGRASI & INISIALISASI
================================================================

----------------------------------------------------------------
FILE: 001_init_schema.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat schema dasar PostgreSQL:
      security    → data master/keamanan (Spreadsheet A).
      transaksi   → ledger komersial (Spreadsheet B).
      operasional → data operasional (Spreadsheet C).
  - Bersifat idempotent (CREATE SCHEMA IF NOT EXISTS).

----------------------------------------------------------------
FILE: 002_security_tables.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat seluruh tabel schema `security.*` yang mencerminkan
    1 sheet = 1 tabel dari Spreadsheet A:
      users, role, permission, role_permission, user_role,
      user_scope, audit_log, request, output, chat_log, setting,
      reference, action_matrix, api_action, security_model,
      import_mapping, data_dictionary, intent_pattern, constraint,
      source_registry.

FITUR:
  - Menambahkan kolom bantu sync:
      _sync_updated_at TIMESTAMPTZ
      _sync_hash       TEXT
      _sync_origin     TEXT
  - Menambahkan PK surrogat `_pattern_id BIGSERIAL` untuk
    intent_pattern (AUDIT-FIX SQL-12).
  - CHECK constraint `chk_users_status` (AUDIT-FIX SQL-15).
  - Blok DO idempotent untuk PK dan UNIQUE (FIX-BUG-01).
  - Semua kolom timestamp memakai TIMESTAMPTZ (AUDIT-FIX SQL-07).
  - UNIQUE (phrase, intent) dengan dedup baris terlebih dahulu.

CATATAN:
  - Dijalankan pada schema `security`.

----------------------------------------------------------------
FILE: 003_transaksi_tables.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat 6 tabel schema `transaksi.*`:
      penjualan, piutang, invoice, pembayaran, pendapatan, komisi.
  - Kolom mengikuti sheet `Skema_PostgreSQL_Transaksi_Database.xlsx`.

FITUR:
  - Menambahkan kolom `_source_sheet TEXT` untuk traceability
    (AUDIT-FIX SQL-11).
  - Menambahkan `_row_id BIGSERIAL` sebagai PK surrogat
    (AUDIT-FIX SQL-08).
  - Index komposit (agen, _row_id) dan (_source_sheet) untuk
    performa adapter B.

CATATAN:
  - Sheet "Invoice": kolom G = jumlah_invoice, H = pembayaran,
    I = jatuh_tempo, J = total.
  - Sheet "pembayaran": kolom D = jumlah_invoice.

----------------------------------------------------------------
FILE: 004_operasional_tables.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat 4 tabel schema `operasional.*`:
      produksi, cctv, pengiriman, riject.
  - Kolom mengikuti sheet `Operasional_database.xlsx`.

FITUR:
  - Kolom `_source_sheet TEXT` (nama sheet C "<DD> <SHIFT>").
  - Kolom `_row_id BIGSERIAL` sebagai PK surrogat.
  - [AUDIT-FIX SQL-06] Kolom `riject.jam` diubah dari NUMERIC
    ke TEXT agar mendukung format "HH:MM".

----------------------------------------------------------------
FILE: 005_indexes.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat seluruh index untuk schema security, transaksi,
    dan operasional.

INDEX SECURITY:
  - users(username), users(nomor_whatsapp), users(role_id)
  - role_permission(role_id), role_permission(permission_id)
  - user_scope(user_id)
  - request(user_id), output(request_id)
  - chat_log(user_id), chat_log(request_id)
  - user_role(user_id), user_role(role_id)
  - audit_log(user_id), audit_log("timestamp")

INDEX TRANSAKSI:
  - penjualan(tanggal), penjualan(agen)
  - piutang(tanggal), piutang(agen)
  - invoice(agen)
  - pembayaran(tanggal), pembayaran(agen)
  - pendapatan(tanggal), pendapatan(agen)
  - komisi(tanggal), komisi(agen)

INDEX OPERASIONAL:
  - produksi(tanggal), produksi(shift), produksi(nama_produk)
  - cctv(mobil), cctv(nama_produk)
  - pengiriman(tanggal), pengiriman(mobil), pengiriman(nama_produk)
  - riject(tanggal), riject(mobil), riject(nama_produk)

CATATAN:
  - Semua CREATE INDEX IF NOT EXISTS (idempotent).

----------------------------------------------------------------
FILE: 006_sync_constraints.sql
----------------------------------------------------------------
FUNGSI:
  - Menyesuaikan UNIQUE constraint & menambahkan kolom bantu sync
    untuk tabel transaksi & operasional.

PERUBAHAN:
  - [AUDIT-FIX SQL-01, SQL-03] Menghapus UNIQUE lama yang
    bermasalah (uq_penjualan_key, uq_piutang_key, uq_invoice_key,
    uq_pembayaran_key, uq_pendapatan_key, uq_komisi_key) karena
    multi-transaksi per hari.
  - [AUDIT-FIX SQL-02] UNIQUE cctv memakai _source_sheet:
      UNIQUE (_source_sheet, mobil, supir_kenek, nama_produk)
  - UNIQUE produksi: (tanggal, shift, nama_produk).
  - UNIQUE pengiriman: (tanggal, shift, mobil, supir_kenek,
    nama_produk).
  - UNIQUE riject: (tanggal, shift, mobil, keterangan,
    nama_produk).
  - Menambahkan kolom _sync_updated_at dan _sync_hash untuk
    tabel transaksi & operasional.
  - Semua ADD CONSTRAINT dibungkus DO block idempotent
    (AUDIT-FIX SQL-05).

----------------------------------------------------------------
FILE: 007_sync_infrastructure.sql
----------------------------------------------------------------
FUNGSI:
  - Membuat schema `sync` dan infrastruktur sinkronisasi.

TABEL:
  - sync.table_keys     : peta kolom logical key per tabel.
  - sync.outbox         : antrean perubahan PG → Sheets.
  - sync.processed_keys : idempotency dedup.
  - sync.sheet_state    : tracking revisi & push terakhir.
  - sync.conflict_log   : jejak konflik LWW.

VIEW:
  - sync.metrics        : ringkasan status sinkronisasi.

INDEX:
  - idx_outbox_status_next_try (partial).
  - idx_outbox_table.
  - idx_outbox_status_only (AUDIT-FIX SQL-10).
  - idx_processed_keys_age.
  - idx_conflict_table_time.

----------------------------------------------------------------
FILE: 008_sync_triggers.sql
----------------------------------------------------------------
FUNGSI:
  - Mendefinisikan trigger generik untuk mengisi `sync.outbox`
    setiap INSERT/UPDATE/DELETE pada tabel yang terdaftar di
    `sync.table_keys`.

ATURAN:
  - Anti-loop: trigger NO-OP bila `sync.origin = 'SHEETS'`.
  - NO-OP bila tabel read_only = TRUE.
  - [AUDIT-FIX SQL-04] Tabel A yang ditulis API
    (users, user_role, audit_log, request, output, chat_log)
    di-set read_only=FALSE.
  - Tabel A dokumentasi/config tetap read_only=TRUE.
  - Tabel B/C semuanya read_only=TRUE (tidak ada outbox).

REGISTRASI:
  - Mengisi `sync.table_keys` untuk semua tabel A/B/C.
  - Membuat trigger `trg_sync_outbox` pada setiap tabel.

FUNGSI:
  - sync.enqueue_outbox() → trigger function.
      Menyusun payload JSONB (new/old) berdasarkan TG_OP.

----------------------------------------------------------------
FILE: 009_sync_columns.sql
----------------------------------------------------------------
FUNGSI:
  - Melengkapi kolom bantu sync (_sync_updated_at, _sync_hash,
    _sync_origin) untuk seluruh tabel target sync engine.

CATATAN:
  - [AUDIT-FIX SQL-13] File ini REDUNDAN dengan 002, tetapi
    tetap dipertahankan sebagai safety net (idempotent).
  - Menambahkan _sync_origin ke transaksi.* dan operasional.*
    (kolom _sync_updated_at dan _sync_hash sudah ditambah di
    006).

----------------------------------------------------------------
FILE: 010_widen_text_columns.sql
----------------------------------------------------------------
FUNGSI:
  - Memperlebar kolom VARCHAR yang menyimpan request_id /
    message_id agar tidak overflow saat sync dari Spreadsheet A.

TABEL:
  - security.request   → request_id VARCHAR(255)
  - security.output    → request_id VARCHAR(255)
  - security.chat_log  → request_id VARCHAR(255),
                          message_id VARCHAR(255)
  - security.audit_log → request_id VARCHAR(255)

================================================================
DOKUMEN BUSINESS LOGIC
================================================================

----------------------------------------------------------------
FILE: logic_skema_security_database.txt
----------------------------------------------------------------
FUNGSI:
  - Dokumen business logic schema `security`.
  - Sumber logic dari codebase Python:
      password.py, authentication.py, auth_service.py,
      session.py, jwt.py, authorization.py, scope.py, rbac.py,
      runtime.py, identity_cache.py, settings_loader.py,
      user_service.py, role_service.py, permission_service.py,
      mutation_audit.py, middleware.py, users.py,
      registration.py, audit.py.

CAKUPAN:
  1. Autentikasi (username/password, WhatsApp auto-login).
  2. Password policy (PBKDF2-HMAC-SHA256, 310k iterasi).
  3. JWT session (HS256, session_id, sender binding).
  4. RBAC + scope authorization.
  5. User registration & approval.
  6. Security settings (dB_setting).
  7. Audit log (fail-closed).
  8. Identity cache (L1 in-memory, L2 Redis).
  9. Middleware keamanan (public paths, permission map).
 10. Constraint & trigger PostgreSQL.
 11. API endpoint mapping.

----------------------------------------------------------------
FILE: logic_skema_transaksi_database.txt
----------------------------------------------------------------
FUNGSI:
  - Dokumen business logic schema `transaksi`.
  - Sumber logic dari codebase Python:
      adapters/spreadsheet_b/ledger.py, invoice_service.py,
      payment_service.py, commission_service.py,
      receivable_service.py, reports/*.

CAKUPAN:
  1. Ledger B sebagai sumber kebenaran.
  2. Sheet = agen = customer.
  3. Baris = transaksi (record_id = "<sheet>:<row_number>").
  4. Header yang dikenali (17 kolom A–Q).
  5. Perhitungan nilai transaksi (row_total, dec).
  6. Invoice (batching 7 transaksi).
  7. Invoice Gate (10 checks + dual control).
  8. Post invoice (write kolom manual JATUH TEMPO /
     CATATAN JATUH TEMPO).
  9. Piutang berjalan (kolom L batch terakhir).
 10. Laporan invoice (10-field).
 11. Laporan pembayaran (5-field).
 12. Komisi tiered (BASE=750, AMBIL≥10.500, KIRIM≥12.000).
 13. Pembayaran (record_payment, update dilarang).
 14. Status pendapatan (Batal/Lunas/Jatuh Tempo/Belum Lunas).
 15. Laporan penjualan.
 16. Constraint & trigger PostgreSQL.
 17. API endpoint mapping.

----------------------------------------------------------------
FILE: logic_skema_operasional_database.txt
----------------------------------------------------------------
FUNGSI:
  - Dokumen SQL (`006_business_logic.sql`) untuk constraint,
    function, dan COMMENT schema operasional & transaksi.

CAKUPAN:
  - CHECK constraint status:
      users.status, chat_log.direction, pendapatan.status,
      cctv.status, cctv.selisih_status.
  - CHECK constraint shift (format S#) untuk produksi,
    pengiriman, riject.
  - CHECK constraint nama_produk (KT/KK/SERUT 20KG/REJECT).
  - UNIQUE constraint operasional (uq_produksi_key, uq_cctv_key,
    uq_pengiriman_key, uq_riject_key).
  - FUNCTION transaksi.fn_get_status(...) → port Python
    get_status().
  - COMMENT pada tabel security, transaksi, operasional.

================================================================
SKRIP PYTHON
================================================================

----------------------------------------------------------------
FILE: __init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `scripts.db`.
  - Memungkinkan eksekusi `python -m scripts.db.<nama>`.

----------------------------------------------------------------
FILE: env.txt
----------------------------------------------------------------
FUNGSI:
  - Contoh konfigurasi database untuk skrip db.

ISI:
  DB_HOST=localhost
  DB_PORT=5432
  DB_NAME=erp_sistadim
  DB_USER=erp_admin
  DB_PASSWORD=myproject2026
  DB_POOL_SIZE=10
  DB_MAX_OVERFLOW=20
  DB_ECHO=false
  DB_RO_USER=erp_ro
  DB_RO_PASSWORD=myproject2026
  DATABASE_URL=postgresql+psycopg://...

CATATAN:
  - Sync engine canonical memakai `PG_DSN` dari env.txt root,
    bukan DATABASE_URL di file ini.

----------------------------------------------------------------
FILE: setup_database.sh
----------------------------------------------------------------
FUNGSI:
  - Shell script untuk setup database PostgreSQL awal.
  - Menjalankan seluruh file SQL migrasi (001–010) secara
    berurutan.
  - Memuat konfigurasi dari `env.txt`.

CATATAN:
  - Isi script tidak disertakan pada cuplikan; hanya
    keberadaannya tercatat di struktur proyek.
  - Setelah script ini selesai, jalankan
    `python scripts/db/drive_watch_setup.py` untuk memasang
    trigger outbox.

----------------------------------------------------------------
FILE: drive_watch_setup.py
----------------------------------------------------------------
FUNGSI:
  - Registrasi tabel sync + trigger outbox (idempotent).
  - Menjalankan `007_sync_infrastructure.sql` dan
    `008_sync_triggers.sql`.

PENGGUNAAN:
  python scripts/db/drive_watch_setup.py

ALUR:
  1. Buka file SQL.
  2. Pisahkan statement by `;` di level top-level (abaikan di
     dalam $$...$$).
  3. Eksekusi tiap statement via pg_engine.begin().

FUNGSI UTAMA:
  - main() -> int
  - _split_statements(sql) -> list[str]

EXIT CODE:
  - 0 = sukses.
  - 2 = file SQL tidak ditemukan.

CATATAN:
  - Aman dijalankan berulang kali (idempotent).

----------------------------------------------------------------
FILE: sync_bidirectional.py
----------------------------------------------------------------
FUNGSI:
  - Entry point CLI sinkronisasi Google Sheets ⇄ PostgreSQL.

PENGGUNAAN (dari root project):
  python -m scripts.db.sync_bidirectional --pull-only
  python -m scripts.db.sync_bidirectional --push-only
  python -m scripts.db.sync_bidirectional --full
  python -m scripts.db.sync_bidirectional --tab dB_users
  python -m scripts.db.sync_bidirectional --list-tabs

CAKUPAN:
  - PULL A/B/C via `UpsertEngine.pull_source()`:
      A: 1 sheet = 1 tabel (security.*).
      B: N sheet agen → 6 tabel transaksi (REPLACE per agen).
      C: N sheet shift → 4 tabel operasional (REPLACE per
         shift/_source_sheet).
  - PUSH hanya untuk source A (tabel non read-only).
  - B/C tidak dipush karena semua read_only=TRUE (anti-loop).

FUNGSI UTAMA:
  - _build_clients() -> dict[str, SheetsClient]
  - _build_upsert_engine(clients) -> UpsertEngine
  - _parse_args(argv) -> Namespace
  - _cmd_list_tabs() -> int
      Menampilkan peta tab A/B/C.
  - _cmd_pull(clients) -> int
  - _cmd_push(clients) -> int
  - _cmd_tab(clients, tab) -> int
  - main(argv) -> int

KONSTANTA:
  - _A_TABS = frozenset sheet source A.

CATATAN:
  - WAJIB dijalankan sebagai module (`-m`) agar paket `src`
    dapat diimpor tanpa PYTHONPATH.

----------------------------------------------------------------
FILE: sync_worker.py
----------------------------------------------------------------
FUNGSI:
  - Entry point worker sinkronisasi (loop daemon).

PENGGUNAAN:
  python scripts/db/sync_worker.py             # foreground
  python scripts/db/sync_worker.py --once      # satu kali tick
  python scripts/db/sync_worker.py --snapshot  # cetak metrics
  python scripts/db/sync_worker.py --conflicts N

ALUR:
  1. Validasi kredensial (validate_credentials).
  2. Bangun SheetsClient per source dari SOURCE_TO_ID.
  3. Bangun SyncWorker dengan pg_engine + clients.
  4. Mode:
       --once       → satu kali `_tick()`.
       --snapshot   → SyncMonitor.snapshot() (JSON).
       --conflicts N → SyncMonitor.recent_conflicts(N) (JSON).
       default      → `run_forever()`.

FUNGSI UTAMA:
  - _build_worker() -> SyncWorker
  - main(argv) -> int

CATATAN:
  - Cocok dijalankan sebagai service (systemd/supervisor).
  - Worker menangani PULL A/B/C, PUSH A, dan housekeeping
    (purge outbox/processed_keys).

----------------------------------------------------------------
FILE: audit_spreadsheet_vs_pg.py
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
  - Source A:
      * Header setiap tab dB_* dibandingkan dengan A_SCHEMA.
      * Jumlah baris EFEKTIF per sheet (semantik sama dengan
        UpsertEngine.pull_sheet()):
          - baris dengan logical_key kosong di-skip.
          - baris duplikat hanya 1 yang di-upsert.
      * Dibandingkan dengan count(*) tabel security.<tabel>.
      * Detail skip_kosong/skip_duplikat ditampilkan.

  - Source B:
      * Setiap tab agen dijalankan transform spreadsheet_b.
      * Dibandingkan dengan count(*) tabel transaksi.* per
        tabel target: penjualan, piutang, invoice, pembayaran,
        pendapatan, komisi.
      * Cross-check konsistensi antar tabel
        (penjualan = pendapatan = komisi).

  - Source C:
      * Setiap tab shift "<DD> S#" dijalankan transform
        spreadsheet_c.
      * Dibandingkan dengan count(*) tabel operasional.*
        per tabel target: produksi, cctv, pengiriman, riject.
      * Tab non-shift dilaporkan (di-skip).

KELAS:
  - AuditRow (dataclass, frozen)
      Fields: source, scope, expected, actual, status, detail.

FUNGSI UTAMA:
  - _pg_count(schema, table) -> int
      Count rows via SQLAlchemy (identifier divalidasi whitelist
      regex).
  - _count_expected_a_rows(values, header, logical_key)
      -> (expected_pg_rows, empty_rows, duplicate_rows)
  - audit_a(client, verbose) -> list[AuditRow]
  - audit_b(client, verbose) -> list[AuditRow]
  - audit_c(client, verbose) -> list[AuditRow]
  - _print_section(title, rows) -> int
  - _parse_args(argv) -> Namespace
  - _build_clients(sources) -> dict
  - main(argv) -> int

EXIT CODE:
  - 0 = semua OK (tidak ada BEDA).
  - 1 = minimal satu pemeriksaan BEDA.
  - 2 = error fatal (kredensial hilang, dsb.).

CATATAN:
  - Read-only; tidak mengubah data.
  - Gunakan setelah `sync_bidirectional --pull-only` untuk
    memverifikasi mirror PostgreSQL.

================================================================
ALUR KERJA TIPIKAL
================================================================

SETUP AWAL DATABASE
--------------------
  1. siapkan PostgreSQL & .env (PG_DSN).
  2. bash scripts/db/setup_database.sh          # 001–010
  3. python scripts/db/drive_watch_setup.py    # 007 + 008
  4. python -m scripts.db.sync_bidirectional --pull-only
  5. python -m scripts.db.audit_spreadsheet_vs_pg --source all -v

SINKRONISASI RUTIN
------------------
  - Worker (daemon):
      python scripts/db/sync_worker.py
  - Sinkronisasi manual satu kali:
      python -m scripts.db.sync_bidirectional --pull-only
      python -m scripts.db.sync_bidirectional --push-only

AUDIT PERIODIK
--------------
  - python -m scripts.db.audit_spreadsheet_vs_pg --source all -v
  - Cek exit code: 0 = OK, 1 = ada BEDA, 2 = error fatal.

MONITORING
----------
  - python scripts/db/sync_worker.py --snapshot
  - python scripts/db/sync_worker.py --conflicts 20

================================================================
CATATAN UMUM
================================================================

1. Skrip sinkronisasi WAJIB dijalankan sebagai module (`-m`)
   agar paket `src` dapat diimpor.
2. File SQL migrasi (001–010) bersifat idempotent; aman
   dijalankan ulang.
3. Sync engine canonical memakai `PG_DSN` dari .env root.
   `scripts/db/env.txt` hanya konfigurasi contoh.
4. Spreadsheet A ditulis oleh API (users, user_role, audit_log,
   request, output, chat_log) → read_only=FALSE.
   Spreadsheet A dokumentasi & Spreadsheet B/C semua
   read_only=TRUE.
5. Anti-loop: pull SET LOCAL sync.origin = 'SHEETS'; trigger
   outbox NO-OP saat origin = 'SHEETS'.
6. Audit script mencerminkan semantik UpsertEngine, bukan
   sekadar count(*) mentah.
7. Setelah schema berubah, jalankan ulang migrasi atau
   sesuaikan file SQL-nya.

================================================================
SELESAI
================================================================