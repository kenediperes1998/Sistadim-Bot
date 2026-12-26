================================================================
TUJUAN
================================================================

Direktori `src/database` menyediakan lapisan akses data (data access
layer) untuk SISTADIM. Sejak migrasi ke PostgreSQL, seluruh
service/repository memakai gateway PostgreSQL sebagai sumber utama,
sedangkan Google Sheets hanya diakses oleh modul sinkronisasi
(`src/sync/*`).

Modul di direktori ini menyediakan:
  - Engine PostgreSQL (SQLAlchemy) sebagai satu-satunya sumber data.
  - Gateway singleton PostgreSQL (BaseGateway).
  - Repository generik (GoogleSheetsRepository) yang kompatibel
    dengan pemanggil lama, tetapi diarahkan ke PostgreSQL.
  - Query helper (DatabaseQuery) dan report repository.
  - Kumpulan exception database.
  - Diagnostik gateway.

================================================================
STRUKTUR DIREKTORI
================================================================

src/database/
├── __init__.py
├── connection.py
├── diagnostics.py
├── exceptions.py
├── query.py
├── report_repository.py
├── repository.py
├── show_database.py
└── gateways/
    ├── __init__.py
    ├── base.py
    ├── google_sheets_api.py
    ├── postgres_gateway.py
    └── singleton.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/database/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.database`.
  - Tidak berisi logika bisnis.

----------------------------------------------------------------
FILE: src/database/connection.py
----------------------------------------------------------------
FUNGSI:
  - Menyediakan engine PostgreSQL (SQLAlchemy) sebagai sumber
    utama data dan gateway singleton untuk kompatibilitas.
  - Menyediakan helper diagnostik / circuit (kompatibilitas).

VARIABEL MODUL:
  - pg_engine: Engine (SQLAlchemy) ke PostgreSQL.
      Dibangun sekali saat modul diimpor.
      pool_pre_ping=True, pool_size=5, max_overflow=10.

FUNGSI:
  - _resolve_pg_dsn() -> str
      Mengambil DSN dari settings.pg_dsn (single source of truth),
      fallback: PG_DSN → SYNC_PG_DSN → default.

  - _build_pg_engine() -> Engine
      Membangun engine PostgreSQL dari DSN.

  - get_engine() -> Engine
      Mengembalikan engine PostgreSQL.

  - get_database_client()
      Mengembalikan gateway tunggal (PostgreSQL) via
      `src.database.gateways.singleton.get_gateway()`.

  - reset_database_client() -> None
      Reset singleton gateway (untuk test / shutdown).

  - circuit_is_open() -> bool
      Kompatibilitas: PostgreSQL selalu mengembalikan False.

  - get_database_health() -> dict
      Health check gateway PostgreSQL.

  - get_database_diagnostics(source) -> list[str]
      Daftar worksheet/tabel yang dilayani gateway untuk source
      A/B/C.

  - get_database_headers(source, worksheet) -> list[str]
      Header kolom worksheet/tabel gateway untuk source A/B/C.

CATATAN:
  - Koneksi Google Sheets TIDAK dihapus; hanya dipakai oleh
    `src/sync/sheets_client.py`.
  - Fungsi `get_database_client` dipertahankan namanya untuk
    kompatibilitas pemanggil lama, tetapi sekarang mengembalikan
    gateway PostgreSQL.

----------------------------------------------------------------
FILE: src/database/diagnostics.py
----------------------------------------------------------------
FUNGSI:
  - Diagnostik runtime untuk gateway database.

PENGGUNAAN:
  python -m src.database.diagnostics
  python -m src.database.diagnostics A:dB_users

FUNGSI:
  - main() -> int
      Mencetak:
        - Status gateway (health).
        - Daftar worksheet per source (A/B/C).
        - Header kolom worksheet tertentu (opsional).

CATATAN:
  - Tidak mencetak kredensial atau ID spreadsheet lengkap.
  - Exit code: 0 = OK, 1 = ada error.

----------------------------------------------------------------
FILE: src/database/exceptions.py
----------------------------------------------------------------
FUNGSI:
  - Hirarki exception untuk lapisan database.

KELAS:
  - DatabaseError(Exception)              → base error.
  - DatabaseConnectionError(DatabaseError) → koneksi gagal.
  - WorksheetNotFoundError(DatabaseError)  → worksheet tidak ada.
  - RecordNotFoundError(DatabaseError)     → record tidak ada.
  - DuplicateRecordError(DatabaseError)    → duplikat record.
  - DatabaseValidationError(DatabaseError) → validasi gagal.
  - DatabaseOperationError(DatabaseError)  → error operasi umum.

CATATAN:
  - Digunakan oleh repository, query, dan service.

----------------------------------------------------------------
FILE: src/database/query.py
----------------------------------------------------------------
FUNGSI:
  - Query helper untuk membaca worksheet melalui repository.

KELAS:
  - DatabaseQuery
      Constructor:
        DatabaseQuery(worksheet_name, source="A")

      Properti:
        - worksheet_name

      Method:
        - headers() -> list[str]
        - all() -> list[dict]
        - find(column, value) -> list[dict]
            Mendorong filter ke gateway agar tidak mengunduh
            seluruh worksheet.
        - find_first(column, value) -> dict | None
        - require(column, value) -> dict
            Raise RecordNotFoundError jika tidak ada.
        - exists(column, value) -> bool
        - count(column=None, value=None) -> int
        - where(filters: dict) -> list[dict]

CATATAN:
  - Fail-closed untuk input kosong (raise DatabaseValidationError).
  - Menggunakan `GoogleSheetsRepository` sebagai backend.

----------------------------------------------------------------
FILE: src/database/report_repository.py
----------------------------------------------------------------
FUNGSI:
  - Fasade kompatibilitas untuk data laporan dari adaptor B/C.

KELAS:
  - ReportDataRepository
      Constructor:
        ReportDataRepository(
          invoice=None, payment=None, production=None, delivery=None
        )

      Method:
        - invoice_batches() -> list[dict]
        - payment_rows() -> list[dict]
        - production_sheets() -> list[str]
        - delivery_sheets() -> list[str]

CATATAN:
  - Tidak pernah membuat worksheet dB_* fiktif untuk B/C.
  - Semua data diambil via adaptor Spreadsheet B/C.

----------------------------------------------------------------
FILE: src/database/repository.py
----------------------------------------------------------------
FUNGSI:
  - Repository generik untuk worksheet/entity.
  - Kompatibel dengan pemanggil lama, tetapi sekarang memakai
    gateway PostgreSQL sebagai backend.

KELAS:
  - GoogleSheetsRepository
      Constructor:
        GoogleSheetsRepository(
          worksheet=None,
          id_column=None,
          source="A",
          worksheet_name=None,
          entity=None,
          client=None,
        )

      Atribut:
        - worksheet_name / worksheet
        - id_column
        - source ("A" | "B" | "C")
        - client (gateway)

      Method:
        - headers() -> list[str]
        - all() -> list[dict]
        - find(filters) -> list[dict]
        - get_by_id(id_column, record_id) -> dict
            Raise NotFoundError jika tidak ada.
        - get(record_id) -> dict
            Memakai self.id_column.
        - insert(data) -> Any
        - create = insert
        - update_by_id(id_column, record_id, data) -> Any
        - update(record_id, data) -> Any
        - delete_by_id(id_column, record_id) -> Any
        - delete(record_id) -> Any

  - SheetsRepository = GoogleSheetsRepository (alias)

FUNGSI INTERNAL:
  - _read_rows(**kwargs) -> list[dict]
      Menangani respons list[dict] atau {"rows": [...]}.

CATATAN:
  - Meskipun namanya "GoogleSheets", repository ini sekarang
    mengarah ke gateway PostgreSQL (via singleton).
  - `source` tetap dipakai untuk memilih schema A/B/C di gateway.

----------------------------------------------------------------
FILE: src/database/show_database.py
----------------------------------------------------------------
FUNGSI:
  - Utilitas CLI untuk menampilkan isi worksheet.

PENGGUNAAN:
  python -m src.database.show_database dB_users

FUNGSI:
  - main() -> None
      Membaca worksheet via gateway dan mencetak setiap baris.

CATATAN:
  - Berguna untuk debugging manual.

================================================================
SUBDIREKTORI: src/database/gateways
================================================================

----------------------------------------------------------------
FILE: src/database/gateways/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Registry gateway.
  - Gateway aktif selalu PostgresGateway.
  - GoogleSheetsApiClient hanya untuk sync engine.

EKSPOR:
  - PostgresGateway
  - singleton
  - build_postgres_gateway()

FUNGSI:
  - build_postgres_gateway() -> PostgresGateway
      Factory cepat untuk repository/service.

CATATAN:
  - GoogleSheetsApiClient TIDAK dijadikan gateway aktif.

----------------------------------------------------------------
FILE: src/database/gateways/base.py
----------------------------------------------------------------
FUNGSI:
  - Interface gateway abstrak yang dipatuhi gateway aktif
    (PostgresGateway) dan gateway sync (GoogleSheetsApiClient).

KELAS:
  - UnsupportedOperationError(Exception)
      Dipakai bila operasi tidak didukung gateway ini.

  - BaseGateway
      Atribut:
        - name: str = "base"

      Method:
        - request(operation, entity="", *, source=None,
                  spreadsheet_id=None, worksheet=None,
                  request_id=None, is_logging=False, **kwargs)
            Harus diimplementasikan subclass.

        - supports(operation) -> bool
        - health() -> dict
        - get_stats() -> dict
        - is_open() -> bool
        - circuit_state() -> str

CATATAN:
  - Interface ini memungkinkan swapping gateway tanpa
    mengubah service/repository.

----------------------------------------------------------------
FILE: src/database/gateways/google_sheets_api.py
----------------------------------------------------------------
FUNGSI:
  - Gateway PRIMARY lama (Google Sheets API v4 via Service Account).
  - Sekarang TIDAK dijadikan gateway aktif; hanya dipakai oleh
    modul sinkronisasi (`src/sync/*`) yang mengakses Sheets.

KELAS:
  - ReadRateLimiter
      Token bucket 60-detik untuk operasi baca.

  - GoogleSheetsApiClient(BaseGateway)
      Constructor:
        GoogleSheetsApiClient(service_account_file=None)

      Method:
        - supports(operation) -> bool
        - request(operation, entity, *, source, spreadsheet_id,
                  worksheet, request_id, is_logging, **kwargs)
            Operasi yang didukung:
              HEALTH, LIST_SHEETS, HEADERS, READ, READ_MANY, RAW,
              CREATE, UPDATE, UPDATE_ROW, DELETE.

FUNGSI INTERNAL:
  - _sanitize_cell(value) -> Any
      Konversi string numerik berformat Sheets (ID/EN/Rp)
      menjadi int/float.
  - _retry_after_seconds(exc) -> float
  - _col_letter(idx0) -> str

KONSTANTA:
  - _SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
  - _SUPPORTED_OPS
  - _CACHE_TTL, _STALE_MAX_AGE, _CACHE_MAX
  - _READ_RATE_PER_MINUTE, _READ_429_ATTEMPTS
  - _BACKOFF_BASE_SEC, _BACKOFF_MAX_SEC, _BACKOFF_JITTER
  - _READ_MANY_BATCH_MAX = 50

CATATAN:
  - Mendukung cache + stale cache + rate limiter + retry
    eksponensial untuk 429/5xx.
  - Protokol respons kompatibel dengan AppsScriptClient (legacy).
  - Meskipun dulu gateway utama, sekarang hanya dipakai untuk
    sync engine.

----------------------------------------------------------------
FILE: src/database/gateways/postgres_gateway.py
----------------------------------------------------------------
FUNGSI:
  - Gateway PostgreSQL (gateway aktif untuk seluruh service
    FastAPI).
  - Menggantikan GoogleSheetsApiClient untuk jalur request.

KELAS:
  - PostgresGateway(BaseGateway)
      Constructor:
        PostgresGateway(engine: Engine)

      Atribut:
        - name = "postgres"
        - engine (properti, akses Engine)

      Method:
        - supports(operation) -> bool
        - health() -> dict
        - get_stats() -> dict
        - is_open() -> bool
        - circuit_state() -> str
        - request(operation, entity, *, source, spreadsheet_id,
                  worksheet, request_id, is_logging, **kwargs)

      Operasi:
        - HEALTH
        - LIST_SHEETS
        - HEADERS
        - READ
        - READ_MANY
        - RAW
        - CREATE
        - UPDATE
        - UPDATE_ROW
        - DELETE

PEMETAAN SOURCE → SCHEMA:
  - Source A: worksheet = nama dB_* → tabel security.*
  - Source B: worksheet = nama tabel transaksi.*
  - Source C: worksheet = nama tabel operasional.*

FUNGSI INTERNAL:
  - _resolve_table(source, worksheet) -> (schema, table)
  - _ident(name) -> str (quote identifier)
  - _list_sheets(source) -> list[str]
  - _table_exists(schema, table) -> bool
  - _columns(schema, table) -> list[str]
  - _exposed_columns(schema, table) -> list[str]
      Menyembunyikan kolom _sync_* dan _row_id.
  - _headers(schema, table) -> list[str]
  - _read(schema, table, filters) -> list[dict]
  - _read_many(source, worksheets, filters) -> dict
  - _read_raw(schema, table) -> list[list]
  - _create(schema, table, data) -> dict
  - _update(schema, table, id_column, record_id, data) -> dict
  - _update_row(schema, table, row_number, data) -> dict
      Menggunakan kolom _row_id sebagai kunci.
  - _delete(schema, table, id_column, record_id) -> dict

KONSTANTA:
  - _A_WORKSHEET_TO_TABLE: peta worksheet A → tabel security.
  - _B_SCHEMA = "transaksi"
  - _C_SCHEMA = "operasional"
  - _SYNC_COLS = {_sync_updated_at, _sync_hash, _sync_origin,
                  _row_id}
  - _SUPPORTED_OPS

CATATAN:
  - Kolom bantu sync dan _row_id disembunyikan dari konsumen.
  - Semua identifier di-quote untuk mencegah injeksi.
  - Query menggunakan SQLAlchemy text() dengan bind parameter.

----------------------------------------------------------------
FILE: src/database/gateways/singleton.py
----------------------------------------------------------------
FUNGSI:
  - Factory singleton gateway utama (PostgreSQL).
  - Menggantikan GoogleSheetsApiClient sebagai gateway FastAPI.

VARIABEL MODUL:
  - _gateway: BaseGateway | None
  - _lock: threading.Lock

FUNGSI:
  - _build_gateway() -> BaseGateway
      Membangun gateway tunggal (PostgreSQL).
      Fail-fast bila engine tidak dapat dibuat.

  - get_gateway() -> BaseGateway
      Double-checked locking untuk singleton.

  - clear_gateway_cache() -> None
      Reset singleton (untuk test/shutdown).

ALIAS:
  - singleton = get_gateway

CATATAN:
  - Gateway aktif selalu PostgresGateway.
  - Google Sheets tidak lagi dipanggil oleh request path;
    hanya oleh `src/sync/*`.

================================================================
ALUR AKSES DATA
================================================================

SERVICE / REPOSITORY
        │
        ▼
get_database_client()  (src/database/connection.py)
        │
        ▼
singleton.get_gateway()  → PostgresGateway
        │
        ▼
PostgresGateway.request(operation, ...)
        │
        ├─ Resolve schema & table dari (source, worksheet)
        ├─ Query ke PostgreSQL via SQLAlchemy
        └─ Kembalikan rows/dict sesuai operasi

Untuk sinkronisasi, SheetsClient (src/sync) mengakses Google
Sheets API secara langsung, bukan melalui gateway ini.

================================================================
CATATAN UMUM
================================================================

1. PostgreSQL adalah sumber utama data untuk request path.
2. Google Sheets hanya diakses oleh sync engine.
3. `GoogleSheetsRepository` dipertahankan namanya untuk
   kompatibilitas, tetapi backend-nya sekarang gateway PostgreSQL.
4. Kolom bantu sync (_sync_*, _row_id) disembunyikan dari konsumen.
5. Gateway singleton dibuat via double-checked locking.
6. Semua identifier SQL di-quote; bind parameter digunakan untuk
   nilai untuk mencegah injeksi.
7. Exception database terpusat di `exceptions.py`.
8. `connection.py` menyediakan engine tunggal (pg_engine) yang
   dipakai oleh seluruh komponen (gateway, sync, repository).

================================================================
SELESAI
================================================================