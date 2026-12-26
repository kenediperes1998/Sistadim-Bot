================================================================
TUJUAN
================================================================

Direktori `src/sync` menyediakan mesin sinkronisasi dua arah
antara PostgreSQL (sumber utama) dan Google Sheets (mirror legacy).

Cakupan:
  - Pull (Sheets → PostgreSQL) untuk source A/B/C.
  - Push (PostgreSQL → Sheets) hanya untuk tabel A yang
    non-read-only.
  - Anti-loop (trigger outbox di-skip bila origin = 'SHEETS').
  - Idempotency (processed_keys).
  - Conflict resolution (Last Write Wins).
  - Observability (metrics, conflict log, sheet state).
  - Worker loop (background daemon).
  - Drive revision polling.

Sumber kebenaran:
  - PostgreSQL = primary store untuk request path FastAPI.
  - Google Sheets = sumber input admin bisnis (legacy), dimirror
    via PULL; hanya tabel A tertentu yang di-PUSH balik.

Aturan anti-loop:
  - Setiap PULL selalu `SET LOCAL sync.origin = 'SHEETS'`.
  - Trigger outbox NO-OP bila origin = 'SHEETS'.
  - Tabel B/C semua read_only=TRUE → tidak ada outbox.

================================================================
STRUKTUR DIREKTORI
================================================================

src/sync/
├── __init__.py
├── config.py
├── conflict.py
├── drive_watch.py
├── idempotency.py
├── mapping.py
├── monitoring.py
├── outbox.py
├── push_engine.py
├── scheduler.py
├── sheets_client.py
├── sync_service.py
├── upsert_engine.py
├── worker.py
└── transforms/
    ├── __init__.py
    ├── spreadsheet_a.py
    ├── spreadsheet_b.py
    └── spreadsheet_c.py

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/sync/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Pintu ekspor publik paket `src.sync`.
  - Mengekspor seluruh simbol utama: config, mapping, sheets,
    outbox, idempotency, conflict, engine, worker, scheduler,
    transforms.

EKSPOR:
  - Konfigurasi: PG_DSN, GOOGLE_CREDENTIALS, GOOGLE_SHEETS_SCOPES,
    SHEETS_WRITE_TIMEOUT, SOURCE_TO_ID, resolve_spreadsheet_id,
    validate_credentials, WORKER_* , SYNC_* , PULL_INTERVAL_*,
    PUSH_INTERVAL_*, PROCESSED_KEYS_RETENTION_DAYS, dst.
  - Mapping: TableMapping, MAPPINGS, BY_SHEET, BY_TABLE,
    B_SOURCE, B_TARGETS, C_SOURCE, C_TARGETS, SHEET_TO_TABLE,
    COLUMNS, columns_for, quoted_columns, table_info,
    mapping_for_sheet, mapping_for_table.
  - Engine: SheetsClient, OutboxRepository, OutboxRow,
    IdempotencyStore, LastWriteWins, ConflictDecision,
    UpsertEngine, PushEngine, DriveWatcher, SyncMonitor,
    SyncWorker, start_sync_scheduler, stop_sync_scheduler,
    transforms.

----------------------------------------------------------------
FILE: src/sync/config.py
----------------------------------------------------------------
FUNGSI:
  - Konfigurasi sync engine: kredensial, DSN, spreadsheet ID,
    interval worker, timeout, flag, dan helper.

KONSTANTA:
  - EXCLUDED_FROM_SHEET = {_sync_updated_at, _sync_hash,
                            _sync_origin}

  - POSITIONAL_MAPPING
      Pemetaan posisi kolom untuk:
        (transaksi, piutang) → 17 kolom (kolom 2 = None).
        (transaksi, invoice) → 14 kolom (kolom 2 = None).

  - GOOGLE_CREDENTIALS (Path) — dari SYNC_GOOGLE_CREDENTIALS
    atau GOOGLE_SERVICE_ACCOUNT_FILE.
  - GOOGLE_SHEETS_SCOPES — scopes untuk Sheets & Drive read-only.
  - SHEETS_WRITE_TIMEOUT
  - PG_DSN — single source of truth (dari settings.pg_dsn).
  - SOURCE_TO_ID: {"A": id, "B": id, "C": id}
  - WORKER_POLL_SECONDS, WORKER_BATCH_SIZE, WORKER_MAX_TRIES,
    WORKER_BACKOFF_BASE, WORKER_BACKOFF_MAX
  - SYNC_PULL_ENABLED, SYNC_PUSH_ENABLED
  - PULL_INTERVAL_SECONDS, PUSH_INTERVAL_SECONDS
  - PROCESSED_KEYS_RETENTION_DAYS
  - SYNC_INTERVAL = PULL_INTERVAL_SECONDS
  - SYNC_COL_HASH/UPDATED/ORIGIN
  - SYNC_PG_AUTHORITATIVE (bool)
  - SYNC_PUSH_CHUNK

FUNGSI:
  - positional_map(schema, table) -> list | None
  - reverse_positions(schema, table) -> dict[str, int]
  - resolve_spreadsheet_id(source) -> str
  - validate_credentials() -> None
  - load_settings() -> Settings

DATACLASS:
  - Settings (frozen)
      Fields: pg_dsn, google_credentials, spreadsheet_ids,
              push_max_tries, push_base_backoff_seconds,
              idle_sleep_seconds, busy_sleep_seconds,
              sheets_scopes.

----------------------------------------------------------------
FILE: src/sync/mapping.py
----------------------------------------------------------------
FUNGSI:
  - Pemetaan sheet ⇄ tabel untuk sync engine.

DATACLASS:
  - TableMapping (frozen)
      Fields: sheet, source, schema, table, logical_key,
              read_only.

KONSTANTA:
  - _A_SHEET_TO_TABLE: mapping worksheet A → tabel security.*.
  - MAPPINGS: tuple TableMapping untuk seluruh tabel A.
      Setiap sheet A memiliki logical_key (biasanya ID tunggal).
  - BY_SHEET / BY_TABLE: index cepat berdasarkan sheet/tabel.
  - B_SOURCE = "B"
  - B_TARGETS: dict target B (6 tabel):
      penjualan, piutang, invoice, pembayaran, pendapatan, komisi.
      Semua read_only=TRUE, replace_on_pull=TRUE.
  - C_SOURCE = "C"
  - C_TARGETS: dict target C (4 tabel):
      produksi, cctv, pengiriman, riject.
      Semua read_only=TRUE, replace_on_pull=TRUE.
  - SHEET_TO_TABLE: peta sheet A → (schema, table, logical_key,
                     source, read_only).
  - COLUMNS: dict (schema, table) → tuple nama kolom kanonik.
  - _PG_RESERVED: keyword PostgreSQL yang perlu di-quote.

FUNGSI:
  - columns_for(schema, table) -> list[str]
  - quoted_columns(schema, table) -> frozenset[str]
  - table_info(sheet) -> (schema, table, logical_key,
                          source, read_only)
  - mapping_for_sheet(sheet) -> TableMapping
  - mapping_for_table(schema, table) -> TableMapping

CATATAN:
  - [FIX P0-01] logical_key B bersifat dokumentatif; identitas
    baris B dijamin oleh REPLACE per agen + _row_id BIGSERIAL.
  - [FIX P0-07] read_only=TRUE untuk semua tabel B/C.
  - [FIX P0-06] _source_sheet wajib ada untuk REPLACE per shift C.

----------------------------------------------------------------
FILE: src/sync/sheets_client.py
----------------------------------------------------------------
FUNGSI:
  - Wrapper Google Sheets API v4 untuk read, write, dan revision
    token.
  - Menggunakan service account.

KELAS:
  - _ReadRateLimiter
      Token bucket 60 detik untuk operasi baca.

  - SheetsClient
      Constructor: SheetsClient(spreadsheet_id)
      Classmethod: for_source(source) -> SheetsClient
      Properti: spreadsheet_id

      Method read:
        - revision() -> str
        - title() -> str
        - list_tabs() -> list[str]
        - read_tab(tab) -> list[list]
        - read_range(tab, a1_range) -> list[list]

      Method write:
        - update_cell(tab, row, col_letter, value)
        - update_row(tab, row, start_col, values)
        - append_row(tab, values) -> int
        - delete_row(tab, row_number)
        - write_tab(tab, values)
        - ensure_header(tab, header)

      Method internal:
        - _execute_read_with_retry(builder, label)

FUNGSI MODUL:
  - _resolve_read_rate_per_minute() -> float
  - _retry_after_seconds(exc) -> float
  - _col_index(letter) -> int
  - _col_letter(idx) -> str

KONSTANTA:
  - _READ_RETRY_ATTEMPTS (default 5)
  - _BACKOFF_BASE_SEC, _BACKOFF_MAX_SEC, _BACKOFF_JITTER
  - _READ_RATE_PER_MINUTE_DEFAULT = 55.0

CATATAN:
  - [FIX 429-RATE-LIMITER] Menggantikan _ReadGate (fixed 0.2s)
    dengan token bucket kapasitas 55/menit.
  - Rate limiter hanya untuk read; write tidak ditekan.
  - Retry eksponensial + jitter + Retry-After untuk 429/5xx.

----------------------------------------------------------------
FILE: src/sync/outbox.py
----------------------------------------------------------------
FUNGSI:
  - Repository untuk tabel `sync.outbox` (antrean PG → Sheets).

DATACLASS:
  - OutboxRow
      Fields: id, schema_name, table_name, op, key, payload,
              origin, tries.

KELAS:
  - OutboxRepository
      Constructor:
        OutboxRepository(engine)

      Method:
        - enqueue(schema_name, table_name, op, key, payload,
                  origin="PG") -> None
        - claim_batch(size, max_tries) -> list[OutboxRow]
            SELECT FOR UPDATE SKIP LOCKED → UPDATE status
            IN_FLIGHT.
        - mark_done(row_id) -> None
        - mark_failed(row_id, error, next_try_at, dead=False)
        - requeue_stale_inflight(ttl_seconds) -> int
        - purge_done(retention_days) -> int
        - has_pending_for_key(schema, table, key) -> bool

CATATAN:
  - Tabel diisi oleh trigger `sync.enqueue_outbox`
    (008_sync_triggers.sql).
  - Hanya tabel A non-read-only yang menghasilkan outbox.

----------------------------------------------------------------
FILE: src/sync/idempotency.py
----------------------------------------------------------------
FUNGSI:
  - Idempotency & dedup berbasis tabel `sync.processed_keys`.

KELAS:
  - IdempotencyStore
      Constructor:
        IdempotencyStore(engine)

      Method:
        - seen(key, direction, revision) -> bool
        - mark(key, direction, revision) -> None
        - purge(retention_days) -> int

FUNGSI INTERNAL:
  - _hash_key(key) -> str
      SHA-256 dari JSON key.

CATATAN:
  - Direction: "PULL" | "PUSH".
  - Revision: token revisi sheet atau kombinasi (op:id) untuk
    push.

----------------------------------------------------------------
FILE: src/sync/conflict.py
----------------------------------------------------------------
FUNGSI:
  - Logika Last Write Wins (LWW) untuk konflik Sheets vs PG.

DATACLASS:
  - ConflictDecision (frozen)
      Fields: winner ("PG" | "SHEETS"), reason,
              pg_ts, sheets_ts.

KELAS:
  - LastWriteWins
      Constructor:
        LastWriteWins(pg_authoritative=True)
      Method:
        - decide(*, pg_ts, sheets_ts, pg_hash, sheets_hash)
              -> ConflictDecision
            Aturan:
              * hash sama → PG (same-hash).
              * pg_ts None → SHEETS.
              * sheets_ts None → PG.
              * pg_ts > sheets_ts → PG.
              * sheets_ts > pg_ts → SHEETS.
              * Tie → PG jika pg_authoritative, else SHEETS.

----------------------------------------------------------------
FILE: src/sync/push_engine.py
----------------------------------------------------------------
FUNGSI:
  - PUSH: PostgreSQL → Sheets via outbox.

KELAS:
  - PushEngine
      Constructor:
        PushEngine(engine, sheets_by_source, outbox, idempotency)

      Method:
        - drain() -> int
            Ambil batch outbox, apply satu per satu.
        - _apply(row) -> None
            Skip bila mapping.read_only=TRUE.
            Idempotency via `processed_keys` (direction=PUSH).
            Cari baris target via key; insert/update/delete.
        - _row_values(row) -> list
            Susun nilai sesuai urutan header sheet.
        - _header_map(client, sheet) -> dict
        - _find_row(client, sheet, col_map, key) -> int
        - _schedule_retry(row, exc)
        - _record_push_state(source, sheet)

FUNGSI MODUL:
  - _to_cell(value) -> Any

KONSTANTA:
  - Menggunakan WORKER_* dari config.

CATATAN:
  - Hanya tabel A non-read-only yang benar-benar dieksekusi.
  - Kolom _sync_* dan _row_id tidak pernah ditulis ke Sheets.

----------------------------------------------------------------
FILE: src/sync/upsert_engine.py
----------------------------------------------------------------
FUNGSI:
  - PULL: Sheets → PostgreSQL.
  - Mode:
      A → UPSERT by logical key (ID-based).
      B → REPLACE per agen.
      C → REPLACE per shift (_source_sheet).

KELAS:
  - UpsertEngine
      Constructor:
        UpsertEngine(engine, sheets_by_source, idempotency,
                     outbox, pg_authoritative=True)

      Method publik:
        - pull_source(source) -> int
            Dispatch ke _pull_source_a / _pull_source_b /
            _pull_source_c.
        - pull_sheet(mapping) -> int
            UPSERT satu sheet A.
        - anomalies -> list[str]

      Method internal:
        - _pull_source_a() -> int
            Iterasi MAPPINGS, panggil pull_sheet(mapping).
        - _pull_source_b() -> int
            Iterasi tab agen Spreadsheet B:
              * Baca tab, split header A–S.
              * Guard: jika transform mengembalikan 0 baris
                padahal ada data → ABORT REPLACE (FIX S-01).
              * Untuk tiap tabel B: _replace_rows(...).
        - _pull_source_c() -> int
            Iterasi tab shift C:
              * Skip master sheet.
              * Parse "<DD> S#".
              * Untuk tiap tabel C: _replace_rows(...).
        - _replace_rows(*, schema, table, delete_filters, rows)
            - DELETE by filter.
            - INSERT batch dengan ON CONFLICT DO NOTHING
              (FIX UNIQUE-CONFLICT).
            - Bind parameter aman p0, p1, ...
              (FIX BIND-PARAM).
            - Sortir by tanggal (FIX SORT-TANGGAL).
            - Set _sync_updated_at / _sync_hash / _sync_origin.
        - _upsert_row(conn, mapping, row, key) -> bool
        - _upsert_row_raw(conn, schema, table, logical_key, row)
              -> bool
            UPSERT dengan ON CONFLICT (logical_key).
        - _record_pull_state(source, sheet_name, revision)
            INSERT/UPDATE sync.sheet_state.
        - _get_sheet_revision(source, sheet_name) -> str | None

FUNGSI MODUL:
  - _hash_row(row) -> str
  - _hash_values(values) -> str
  - _now_iso() -> str
  - _coerce_numeric_string(value) -> Any
  - _normalize(value) -> Any
  - _rows_from_values(values) -> (header, rows)
  - _split_b_rows(values) -> (header, rows, extra_catatan)
      [FIX P0-03] Header duplikat diberi suffix _2, _3.
      [FIX B-HEADER-KOLOM-A] Kolom A tanpa header → "TANGGAL".
      Kolom lain kosong → "__EMPTY_<i>__".

KONSTANTA:
  - _SYNC_COLS = (_sync_updated_at, _sync_hash, _sync_origin)
  - _B_TRANSACTION_COLUMN_COUNT = 17

CATATAN:
  - Guard data-loss (FIX S-01): abort REPLACE bila transform
    mengembalikan 0 baris padahal sumber berisi data.
  - Resilient per-tabel (FIX RESILIENT-B/C): satu tabel gagal
    tidak menghentikan agen/shift lain.
  - Semua pull selalu `SET LOCAL sync.origin = 'SHEETS'`.

----------------------------------------------------------------
FILE: src/sync/worker.py
----------------------------------------------------------------
FUNGSI:
  - Worker sinkronisasi: loop pull A/B/C + push via outbox +
    housekeeping.

KELAS:
  - SyncWorker
      Constructor:
        SyncWorker(engine, sheets_by_source)
          - Membangun OutboxRepository, IdempotencyStore,
            PushEngine, UpsertEngine.

      Method:
        - stop() -> None
        - run_forever() -> None
        - _tick() -> None
        - _do_pull() -> None
            Iterasi source A/B/C via UpsertEngine.pull_source().
            Laporkan anomali.
        - _do_push() -> None
            Requeue stale inflight → drain outbox hingga habis.
        - _housekeeping() -> None
            Purge outbox DONE (7 hari) + purge processed_keys
            (retention).

KONSTANTA:
  - _STALE_INFLIGHT_SECONDS = 300
  - _HOUSEKEEPING_SECONDS = 3600

----------------------------------------------------------------
FILE: src/sync/scheduler.py
----------------------------------------------------------------
FUNGSI:
  - Scheduler kompatibilitas (daemon thread) untuk SyncWorker.

FUNGSI:
  - start_sync_scheduler(_service=None) -> threading.Thread
      Validasi kredensial, bangun SheetsClient per source,
      bangun SyncWorker, jalankan di thread daemon.
  - stop_sync_scheduler() -> None
      Stop worker, join thread, reset state.

VARIABEL MODUL:
  - _worker: SyncWorker | None
  - _thread: threading.Thread | None

CATATAN:
  - Digunakan bila ingin menjalankan sync di dalam proses
    FastAPI (tidak disarankan untuk produksi; lebih baik
    jalankan `scripts/db/sync_worker.py` terpisah).

----------------------------------------------------------------
FILE: src/sync/drive_watch.py
----------------------------------------------------------------
FUNGSI:
  - Deteksi perubahan sheet via polling revisi Drive.

KELAS:
  - DriveWatcher
      Constructor:
        DriveWatcher(engine, sheets_by_source)

      Method:
        - changed_sheets() -> list[str]
            Untuk setiap source, ambil revisi (modifiedTime +
            version) dan bandingkan dengan `sync.sheet_state`.
            Simpan revisi terbaru.
        - _drive_revision(spreadsheet_id) -> str
            Menggunakan Google Drive API v3.
        - _last_revision(source, sheet) -> str | None
        - _save_revision(source, sheet, token) -> None

CATATAN:
  - Push notification Drive tidak diimplementasikan (tidak ada
    webhook tambahan); polling revisi sebagai alternatif.

----------------------------------------------------------------
FILE: src/sync/monitoring.py
----------------------------------------------------------------
FUNGSI:
  - Monitoring metrik sinkronisasi.

KELAS:
  - SyncMonitor
      Constructor:
        SyncMonitor(engine)

      Method:
        - snapshot() -> dict
            SELECT * FROM sync.metrics.
        - recent_conflicts(limit=20) -> list[dict]
            SELECT * FROM sync.conflict_log
            ORDER BY decided_at DESC.
        - sheet_states() -> list[dict]
            SELECT * FROM sync.sheet_state.

----------------------------------------------------------------
FILE: src/sync/sync_service.py
----------------------------------------------------------------
FUNGSI:
  - Sinkronisasi dua arah Google Sheets ⇄ PostgreSQL (mode
    langsung, tanpa worker).
  - Aturan:
      1. PULL selalu dijalankan dulu.
      2. PUSH hanya tab non-read-only.
      3. Anti-loop (SET LOCAL sync.origin='SHEETS').
      4. Idempotent via logical key.

KELAS:
  - SyncService
      Constructor:
        SyncService(engine, sheets_by_source=None,
                    sheets=None)

      Method:
        - pull(tab) -> int
        - _pull_a(tab) -> int
            UPSERT per baris untuk sheet A.
        - push(tab) -> int
            SKIP bila read_only=TRUE.
        - push_in_chunks(tab) -> int
        - sync_all() -> dict
        - sync_tab(tab) -> dict
        - pull_only(tab) -> int
        - push_only(tab) -> int

FUNGSI MODUL:
  - _quote(schema, table, col) -> str
  - _row_hash(row) -> str
  - _now_iso() -> str
  - _to_cell(value) -> str
  - _normalize_header(header) -> list[str]
  - _rows_from_values(values) -> (header, rows)
  - build_sync_service() -> SyncService

CATATAN:
  - Modul ini berbeda dari UpsertEngine (yang lebih modern dan
    mendukung REPLACE per agen/shift + guard data-loss).
  - Digunakan oleh `scripts/db/sync_bidirectional.py`.

================================================================
SUBDIREKTORI: src/sync/transforms
================================================================

----------------------------------------------------------------
FILE: src/sync/transforms/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Mengekspor tiga modul transform:
      spreadsheet_a → copy nilai apa adanya.
      spreadsheet_b → transformasi stateful per sub_agen.
      spreadsheet_c → parser blok per shift.

CATATAN:
  - Setiap modul menyediakan `transform_sheet()` yang
    mengembalikan dict[tabel] → list[dict] + list[anomali].

----------------------------------------------------------------
FILE: src/sync/transforms/spreadsheet_a.py
----------------------------------------------------------------
FUNGSI:
  - Transform Spreadsheet A → tabel security PG.
  - Copy nilai apa adanya tanpa transformasi.

FUNGSI:
  - transform_sheet(header, rows) -> (rows_out, anomalies)
      - Filter kolom yang tidak dikenal.
      - Skip baris kosong.
      - Return list[dict] + list[str].

----------------------------------------------------------------
FILE: src/sync/transforms/spreadsheet_b.py
----------------------------------------------------------------
FUNGSI:
  - Transform Spreadsheet B → 6 tabel transaksi PG.
  - ETL pasif: iterasi baris, ekstraksi cell. Tidak ada
    logika bisnis di sini.

FUNGSI:
  - transform_sheet(header, rows, *, agen_name, audit_now,
                    extra_catatan=None)
        -> (dict[tabel] → rows, list[anomali])

ATURAN KUNCI:
  - [FIX F-GATE] Penentu transaksi HANYA kolom F (JUMLAH):
      * F kosong → skip.
      * F numerik 0 → skip.
      * F numerik ≠ 0 → transaksi.
  - [FIX M1-DATE] Tanggal (kolom A) wajib parseable.
  - Identitas sub_agen (kolom B) wajib ada.
  - [INVOICE-MIRROR] Setiap baris F > 0 menghasilkan satu
    baris invoice (jumlah_invoice ← kolom I, jatuh_tempo ←
    kolom H, pembayaran ← kolom J, total = I − J).
  - Tidak ada state cycle di modul ini.

KONSTANTA:
  - _HEADER_ALIASES: mapping alias header B.
  - _EXTRA_DATE_FORMATS: format tanggal tambahan.

FUNGSI INTERNAL:
  - _has_value(v) -> bool
  - _is_nonzero_amount(v) -> bool
  - _parse_date_multi(value) -> datetime | None
  - _resolve_col(header, candidates) -> str | None
  - _resolve_alias(header, key) -> str | None
  - _get(row, col, default=None) -> Any
  - _gabung_catatan(catatan, extra) -> str

----------------------------------------------------------------
FILE: src/sync/transforms/spreadsheet_c.py
----------------------------------------------------------------
FUNGSI:
  - Transform Spreadsheet C → 4 tabel operasional PG.
  - ETL pasif: iterasi baris, ekstraksi cell, delegasi
    keputusan bisnis ke `src/services/*`.

FUNGSI:
  - transform_sheet(sheet_name, rows,
                    spreadsheet_title=None)
        -> (dict[tabel] → rows, list[anomali])
  - is_master_sheet(sheet_name) -> bool
  - get_period_from_spreadsheet_title(title) -> (year, month)
  - parse_sheet_day_shift(sheet_name) -> (day, shift)
  - get_tanggal_shift_from_sheet(sheet_name,
                                 spreadsheet_title=None)
        -> (iso_date, shift)
  - parse_number(v) -> float | None
  - parse_pengiriman_cctv(rows, tanggal, shift)
        -> (pengiriman_rows, cctv_rows)
  - parse_riject(rows, tanggal, shift, supir_lookup)
        -> list[dict]
  - parse_produksi(rows, tanggal, shift) -> list[dict]

KONSTANTA:
  - _ID_MONTHS: mapping bulan (ID/EN) → angka.
  - _MONTH_KEYS_SORTED
  - _DAY_SHIFT_RE: regex "DD S#".
  - _MASTER_RE: regex "master".
  - _YEAR_RE: regex "20XX".
  - SHIFT_FORMAT = "S{n}"
  - PENGIRIMAN_START_ROW = 3
  - PENGIRIMAN_END_ROW = 14

FUNGSI INTERNAL:
  - _cell(row, col_1based) -> Any
  - _find_row(rows, text) -> int | None

CATATAN:
  - [FIX P0-06] Setiap baris diberi `_source_sheet` = nama sheet
    fisik C (mis. "01 S1") untuk REPLACE per shift.
  - Menggunakan helper dari services:
      cctv_service, pengiriman_service, produk_service,
      produksi_service.

================================================================
ALUR KERJA
================================================================

SINKRONISASI RUTIN (WORKER)
----------------------------
  1. Worker tick (default tiap 30 detik):
       - Setiap 60 detik: PULL A/B/C.
       - Setiap 30 detik: PUSH outbox A.
       - Setiap 1 jam: housekeeping.
  2. PULL A:
       - Iterasi MAPPINGS, UPSERT per baris dengan logical_key.
  3. PULL B:
       - Iterasi tab agen Spreadsheet B.
       - Transform via spreadsheet_b.transform_sheet.
       - REPLACE per agen (DELETE by agen + INSERT).
       - Guard: abort bila transform kosong padahal ada data.
  4. PULL C:
       - Iterasi tab shift "<DD> S#".
       - Transform via spreadsheet_c.transform_sheet.
       - REPLACE per shift (_source_sheet).
  5. PUSH:
       - Ambil batch outbox PENDING/FAILED.
       - Apply ke Sheets untuk tabel A non-read-only.
       - Idempotency via processed_keys.

SINKRONISASI MANUAL
-------------------
  - python -m scripts.db.sync_bidirectional --pull-only
  - python -m scripts.db.sync_bidirectional --push-only
  - python -m scripts.db.sync_bidirectional --full

AUDIT
-----
  - python -m scripts.db.audit_spreadsheet_vs_pg --source all -v

================================================================
KONVENSI UMUM
================================================================

1. PostgreSQL = sumber utama; Google Sheets = mirror.
2. B/C selalu read_only; hanya tabel A tertentu yang di-PUSH
   balik.
3. Anti-loop: pull SET LOCAL sync.origin = 'SHEETS';
   trigger outbox NO-OP saat origin = 'SHEETS'.
4. Idempotency: setiap (key, direction, revision) dicatat di
   sync.processed_keys.
5. Guard data-loss: transorm B/C yang kosong padahal ada data
   sumber → abort REPLACE.
6. Resilient per-tabel: satu tabel gagal tidak menghentikan
   agen/shift lain.
7. Kolom bantu _sync_updated_at, _sync_hash, _sync_origin
   disimpan di semua tabel yang disinkronkan (tidak
   diekspos ke Sheets).
8. _row_id BIGSERIAL = identitas baris stabil untuk
   record_id "<sheet>:<_row_id>".
9. Worker berjalan terpisah dari FastAPI (script
   `scripts/db/sync_worker.py`).
10. `SyncService` (modul ini) adalah mode langsung; `UpsertEngine`
    adalah mode canonical dengan guard lebih lengkap.

================================================================
SELESAI
================================================================