-- 002_security_tables.sql
-- Kolom 100% mengikuti sheet security_database.xlsx (dB_*).
--
-- Daftar tabel di schema `security` (26 tabel, urutan deklarasi):
--    1. users                 ← dB_users
--    2. audit_log             ← dB_audit_log
--    3. role                  ← dB_role
--    4. permission            ← dB_permission
--    5. role_permission       ← dB_role_permission
--    6. user_scope            ← dB_user_scope
--    7. request               ← dB_request
--    8. output                ← dB_output
--    9. chat_log              ← dB_chat_log
--   10. setting               ← dB_setting
--   11. reference             ← dB_reference
--   12. action_matrix         ← dB_action_matrix
--   13. api_action            ← dB_api_action
--   14. user_role             ← dB_user_role
--   15. security_model        ← dB_security_model
--   16. import_mapping        ← dB_import_mapping
--   17. data_dictionary       ← dB_data_dictionary
--   18. intent_pattern        ← dB_intent_pattern
--   19. "constraint"          ← dB_constraint
--   20. source_registry       ← dB_source_registry
--   21. lexicon                  ← runtime learning + staging distillation
--                                  (PG-only, TIDAK di-sync). Diperluas dengan
--                                  kolom `status` (PENDING|APPROVED|REJECTED|
--                                  DISCARDED) untuk menggantikan tabel
--                                  `lexicon_candidate` lama.
--   22. interaction_error_log    ← review kegagalan write interaksi user
--                                  (PG-only, TIDAK di-sync)
--   23. intent                   ← master intent [FIX-INTENT-REGISTRY]
--   24. intent_command           ← dispatch intent → handler [FIX-INTENT-REGISTRY]
--   25. parameter_grammar        ← regex → parameter_type [FIX-INTENT-REGISTRY]
--   26. filter_grammar           ← regex → filter_key [FIX-INTENT-REGISTRY]
--

SET search_path TO security, public;

-- [FIX-LEXICON-LEARNING] Extension untuk GIN trigram index pada
-- kolom `phrase`. Idempotent.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- dB_users
CREATE TABLE IF NOT EXISTS users (
    user_id             VARCHAR(50) PRIMARY KEY,
    username            VARCHAR(100),
    nama                VARCHAR(255),
    jabatan             VARCHAR(100),
    nomor_whatsapp      VARCHAR(30),
    role_id             VARCHAR(50),
    status              VARCHAR(20),
    password_hash       VARCHAR(255),
    last_login_at       TIMESTAMPTZ,
    failed_login_count  INTEGER,
    locked_until        TIMESTAMPTZ,
    scope_required      BOOLEAN,
    email               VARCHAR(255),
    tanggal_masuk       DATE,
    tanggal_keluar      DATE,
    catatan             TEXT,
    created_at          TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ,
    _sync_updated_at    TIMESTAMPTZ,
    _sync_hash          TEXT,
    _sync_origin        TEXT
);

-- [AUDIT-FIX SQL-15] CHECK constraint status user.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_users_status'
          AND conrelid = 'security.users'::regclass
    ) THEN
        ALTER TABLE security.users ADD CONSTRAINT chk_users_status
            CHECK (status IS NULL OR status IN (
                'AKTIF','ACTIVE','NONAKTIF','INACTIVE',
                'LOCKED','SUSPENDED','BANNED','PENDING'
            ));
    END IF;
END $$;

-- dB_audit_log
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id     VARCHAR(50) PRIMARY KEY,
    "timestamp"  TIMESTAMPTZ,
    request_id   VARCHAR(255),
    user_id      VARCHAR(50),
    entity_type  VARCHAR(50),
    entity_id    VARCHAR(50),
    action       VARCHAR(50),
    before_data  TEXT,
    after_data   TEXT,
    reason       TEXT,
    ip_address   VARCHAR(45),
    user_agent   TEXT,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_role
CREATE TABLE IF NOT EXISTS role (
    role_id     VARCHAR(50) PRIMARY KEY,
    role_code   VARCHAR(50),
    role_name   VARCHAR(100),
    description TEXT,
    status      VARCHAR(20),
    created_at  TIMESTAMPTZ,
    updated_at  TIMESTAMPTZ,
    full_access BOOLEAN,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_permission
CREATE TABLE IF NOT EXISTS permission (
    permission_id   VARCHAR(50) PRIMARY KEY,
    module          VARCHAR(100),
    action          VARCHAR(100),
    permission_code VARCHAR(100),
    description     TEXT,
    status          VARCHAR(20),
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_role_permission
CREATE TABLE IF NOT EXISTS role_permission (
    role_permission_id VARCHAR(50) PRIMARY KEY,
    role_id            VARCHAR(50),
    permission_id      VARCHAR(50),
    status             VARCHAR(20),
    created_at         TIMESTAMPTZ,
    _sync_updated_at   TIMESTAMPTZ,
    _sync_hash         TEXT,
    _sync_origin       TEXT
);

-- dB_user_scope
CREATE TABLE IF NOT EXISTS user_scope (
    scope_id    VARCHAR(50) PRIMARY KEY,
    user_id     VARCHAR(50),
    scope_type  VARCHAR(50),
    scope_key   VARCHAR(100),
    scope_value TEXT,
    status      VARCHAR(20),
    created_at  TIMESTAMPTZ,
    updated_at  TIMESTAMPTZ,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_request
CREATE TABLE IF NOT EXISTS request (
    request_id       VARCHAR(255) PRIMARY KEY,
    "timestamp"      TIMESTAMPTZ,
    user_id          VARCHAR(50),
    nomor_whatsapp   VARCHAR(30),
    request_type     VARCHAR(50),
    module           VARCHAR(100),
    action           VARCHAR(100),
    payload          TEXT,
    status           VARCHAR(20),
    response_id      VARCHAR(50),
    error_message    TEXT,
    created_at       TIMESTAMPTZ,
    updated_at       TIMESTAMPTZ,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_output
CREATE TABLE IF NOT EXISTS output (
    output_id    VARCHAR(50) PRIMARY KEY,
    request_id   VARCHAR(255),
    user_id      VARCHAR(50),
    output_type  VARCHAR(50),
    format_code  VARCHAR(50),
    content      TEXT,
    status       VARCHAR(20),
    created_at   TIMESTAMPTZ,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_chat_log
CREATE TABLE IF NOT EXISTS chat_log (
    chat_log_id    VARCHAR(50) PRIMARY KEY,
    "timestamp"    TIMESTAMPTZ,
    user_id        VARCHAR(50),
    nomor_whatsapp VARCHAR(30),
    direction      VARCHAR(10),
    message_id     VARCHAR(255),
    message_type   VARCHAR(50),
    message_text   TEXT,
    request_id     VARCHAR(255),
    status         VARCHAR(20),
    created_at     TIMESTAMPTZ,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- [FIX-LEXICON-LEARNING] Kolom proses distillation untuk continuous
-- learning. PG-only — TIDAK dimasukkan ke A_SCHEMA (database_schema.py)
-- sehingga tidak disinkronkan ke Sheet A `dB_chat_log`.
-- Idempotent: aman dijalankan ulang.
ALTER TABLE security.chat_log
    ADD COLUMN IF NOT EXISTS lexicon_processed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS lexicon_batch_id     TEXT,
    ADD COLUMN IF NOT EXISTS lexicon_skip_reason  VARCHAR(100);

-- dB_setting
CREATE TABLE IF NOT EXISTS setting (
    setting_id    VARCHAR(50) PRIMARY KEY,
    setting_group VARCHAR(100),
    setting_key   VARCHAR(100),
    setting_value TEXT,
    value_type    VARCHAR(50),
    description   TEXT,
    is_active     BOOLEAN,
    updated_by    VARCHAR(50),
    updated_at    TIMESTAMPTZ,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_reference
CREATE TABLE IF NOT EXISTS reference (
    reference_id    VARCHAR(50) PRIMARY KEY,
    reference_type  VARCHAR(100),
    reference_code  VARCHAR(100),
    reference_name  VARCHAR(255),
    reference_value TEXT,
    description     TEXT,
    sort_order      INTEGER,
    status          VARCHAR(20),
    created_at      TIMESTAMPTZ,
    updated_at      TIMESTAMPTZ,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_action_matrix
CREATE TABLE IF NOT EXISTS action_matrix (
    role_id       VARCHAR(50),
    role_name     VARCHAR(100),
    module        VARCHAR(100),
    action        VARCHAR(100),
    permission_id VARCHAR(50),
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT,
    PRIMARY KEY (role_id, module, action, permission_id)
);

-- dB_api_action
CREATE TABLE IF NOT EXISTS api_action (
    module           VARCHAR(100),
    action           VARCHAR(100),
    command_whatsapp VARCHAR(255),
    permission_code  VARCHAR(100),
    audit_required   BOOLEAN,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT,
    PRIMARY KEY (module, action)
);

-- dB_user_role
CREATE TABLE IF NOT EXISTS user_role (
    user_role_id VARCHAR(50) PRIMARY KEY,
    user_id      VARCHAR(50),
    role_id      VARCHAR(50),
    is_primary   BOOLEAN,
    status       VARCHAR(20),
    start_date   DATE,
    end_date     DATE,
    created_by   VARCHAR(50),
    created_at   TIMESTAMPTZ,
    updated_at   TIMESTAMPTZ,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_security_model
CREATE TABLE IF NOT EXISTS security_model (
    component      VARCHAR(100) PRIMARY KEY,
    rule           TEXT,
    implementation TEXT,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_import_mapping
CREATE TABLE IF NOT EXISTS import_mapping (
    source_sheet VARCHAR(100),
    source_field VARCHAR(100),
    final_table  VARCHAR(100),
    final_field  VARCHAR(100),
    note         TEXT,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT,
    PRIMARY KEY (source_sheet, source_field, final_table, final_field)
);

-- dB_data_dictionary
CREATE TABLE IF NOT EXISTS data_dictionary (
    "table"         VARCHAR(100),
    field           VARCHAR(100),
    key_type        VARCHAR(50),
    reference_table VARCHAR(100),
    description     TEXT,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT,
    PRIMARY KEY ("table", field)
);

-- dB_intent_pattern
-- [AUDIT-FIX SQL-12] PK surrogat `_pattern_id BIGSERIAL`.
CREATE TABLE IF NOT EXISTS intent_pattern (
    _pattern_id      BIGSERIAL PRIMARY KEY,
    phrase           TEXT,
    intent           VARCHAR(100),
    operation        VARCHAR(100),
    entity           VARCHAR(100),
    action           VARCHAR(100),
    confidence       NUMERIC(10,4),
    is_correct       BOOLEAN,
    frequency        INTEGER,
    operation_source VARCHAR(100),
    created_at       TIMESTAMPTZ,
    updated_at       TIMESTAMPTZ,
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- [AUDIT-FIX SQL-12] Untuk database existing yang sudah memiliki
-- tabel intent_pattern tanpa `_pattern_id`, tambahkan kolom + PK.
ALTER TABLE security.intent_pattern
    ADD COLUMN IF NOT EXISTS _pattern_id BIGSERIAL;

-- [FIX-BUG-01] Cek keberadaan PK apa pun (contype='p').
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE contype = 'p'
          AND conrelid = 'security.intent_pattern'::regclass
    ) THEN
        ALTER TABLE security.intent_pattern
            ADD CONSTRAINT pk_intent_pattern PRIMARY KEY (_pattern_id);
    END IF;
END $$;

-- UNIQUE (phrase, intent) tetap sebagai business key.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_intent_pattern_phrase_intent'
          AND conrelid = 'security.intent_pattern'::regclass
    ) THEN
        WITH ranked AS (
            SELECT ctid,
                   ROW_NUMBER() OVER (
                       PARTITION BY phrase, intent
                       ORDER BY _sync_updated_at DESC NULLS LAST,
                                updated_at      DESC NULLS LAST
                   ) AS rn
            FROM security.intent_pattern
        )
        DELETE FROM security.intent_pattern
        WHERE ctid IN (SELECT ctid FROM ranked WHERE rn > 1);

        ALTER TABLE security.intent_pattern
            ADD CONSTRAINT uq_intent_pattern_phrase_intent
            UNIQUE (phrase, intent);
    END IF;
END$$;

-- dB_constraint
CREATE TABLE IF NOT EXISTS "constraint" (
    constraint_id   VARCHAR(50) PRIMARY KEY,
    table_name      VARCHAR(100),
    field_name      VARCHAR(100),
    constraint_type VARCHAR(50),
    rule            TEXT,
    enforced_by     VARCHAR(100),
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- dB_source_registry
CREATE TABLE IF NOT EXISTS source_registry (
    source_code     VARCHAR(50) PRIMARY KEY,
    domain          VARCHAR(100),
    logical_name    VARCHAR(255),
    physical_source VARCHAR(255),
    adapter         VARCHAR(100),
    write_policy    VARCHAR(50),
    notes           TEXT,
    status          VARCHAR(20),
    _sync_updated_at TIMESTAMPTZ,
    _sync_hash       TEXT,
    _sync_origin     TEXT
);

-- ============================================================
-- [FIX-LEXICON-LEARNING] Tabel continuous learning
-- ============================================================
-- Alur:
--   chat_log (raw percakapan, sudah ada)
--       │  LexiconDistiller.run_once() (cron harian)
--       ▼
--   lexicon (status='PENDING', is_active=FALSE, butuh review)
--       │  LexiconPromoter.promote() (admin review)
--       ▼
--   lexicon (status='APPROVED', is_active=TRUE)
--       │  LexiconProvider.keywords()
--       ▼
--   NLUPipeline (L2 fuzzy matching)
--
-- [FIX-INTENT-REGISTRY] Sebelumnya ada dua tabel tambahan
-- (lexicon_candidate, lexicon_batch). Keduanya DIGABUNG ke tabel ini:
--   * lexicon_candidate → kolom `status` (PENDING/APPROVED/REJECTED/DISCARDED)
--   * lexicon_batch     → security.audit_log (entity_type='LEXICON_DISTILL')
-- Lihat blok migrasi di akhir file.
-- ============================================================

-- ------------------------------------------------------------------
-- 21. security.lexicon — runtime lexicon (curated + distilled + pending)
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lexicon (
    lexicon_id     BIGSERIAL PRIMARY KEY,
    phrase         TEXT NOT NULL,
    intent         VARCHAR(100) NOT NULL,
    operation      VARCHAR(20),
    entity         VARCHAR(100),
    action         VARCHAR(100),
    confidence     NUMERIC(5,4) NOT NULL,
    priority       INTEGER NOT NULL DEFAULT 100,
    source         VARCHAR(20) NOT NULL,
    is_active      BOOLEAN NOT NULL DEFAULT TRUE,
    language       VARCHAR(10) NOT NULL DEFAULT 'id',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (phrase, intent, language)
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_lexicon_source'
          AND conrelid = 'security.lexicon'::regclass
    ) THEN
        ALTER TABLE security.lexicon
            ADD CONSTRAINT chk_lexicon_source
            CHECK (source IN ('CURATED','DISTILLED','STATIC'));
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_lexicon_confidence'
          AND conrelid = 'security.lexicon'::regclass
    ) THEN
        ALTER TABLE security.lexicon
            ADD CONSTRAINT chk_lexicon_confidence
            CHECK (confidence >= 0 AND confidence <= 1);
    END IF;
END $$;

-- [FIX-INTENT-REGISTRY] Kolom pengganti lexicon_candidate.
-- Semantik:
--   * PENDING   → is_active=FALSE (staging, tidak dipakai runtime)
--   * APPROVED  → is_active=TRUE  (aktif)
--   * REJECTED  / DISCARDED → is_active=FALSE (history)
--
-- Idempotent: `IF NOT EXISTS` membuat aman dijalankan pada DB fresh
-- maupun existing.
ALTER TABLE security.lexicon
    ADD COLUMN IF NOT EXISTS status         VARCHAR(20) NOT NULL DEFAULT 'APPROVED',
    ADD COLUMN IF NOT EXISTS reviewed_by    VARCHAR(50),
    ADD COLUMN IF NOT EXISTS reviewed_at    TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS review_note    TEXT,
    ADD COLUMN IF NOT EXISTS evidence_ids   JSONB   NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS evidence_count INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS claude_reason  TEXT,
    ADD COLUMN IF NOT EXISTS batch_id       TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_lexicon_status'
          AND conrelid = 'security.lexicon'::regclass
    ) THEN
        ALTER TABLE security.lexicon ADD CONSTRAINT chk_lexicon_status
            CHECK (status IN ('PENDING','APPROVED','REJECTED','DISCARDED'));
    END IF;
END $$;

-- ============================================================
-- [FIX-INTERACTION-ERROR-LOG] Tabel review kegagalan write interaksi
-- ============================================================
-- Konteks (data-driven, sesuai codebase):
--   * Setiap interaksi user (WhatsApp webhook, HTTP login, Action
--     Gateway) harusnya tercatat di security.request / security.chat_log
--     / security.output / security.audit_log via
--     `src/whatsapp/request_log.py::enqueue_request_*`.
--   * Bila write ke salah satu tabel di atas gagal (GatewayError,
--     DB error, validasi), `_fallback_write()` dipanggil dan baris
--     kegagalan ditulis juga ke tabel interaction_error_log agar
--     dapat direview lewat SQL.
--   * Tabel ini PG-only (TIDAK di-sync ke Sheet A).
-- ============================================================

-- ------------------------------------------------------------------
-- 22. security.interaction_error_log — review kegagalan write
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS interaction_error_log (
    error_id      BIGSERIAL PRIMARY KEY,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    kind          VARCHAR(40) NOT NULL,
    request_id    VARCHAR(255),
    user_id       VARCHAR(50),
    sender_phone  VARCHAR(30),
    module        VARCHAR(100),
    action        VARCHAR(100),
    error_class   VARCHAR(40) NOT NULL DEFAULT 'UNKNOWN',
    error_message TEXT,
    payload       JSONB NOT NULL DEFAULT '{}'::jsonb,
    retry_count   INTEGER NOT NULL DEFAULT 0,
    status        VARCHAR(20) NOT NULL DEFAULT 'PENDING'
                  CHECK (status IN ('PENDING','REPLAYED','DEAD')),
    last_retry_at TIMESTAMPTZ,
    resolved_at   TIMESTAMPTZ
);

COMMENT ON TABLE security.interaction_error_log IS
    'Log kegagalan write interaksi user ke security.* (request/chat_log/output/audit_log). Diisi oleh src/whatsapp/request_log.py._persist_error_to_db().';

-- ============================================================
-- [FIX-INTENT-REGISTRY] Intent Registry — DB-driven dispatch
-- ============================================================
-- Tujuan:
--   * Menggantikan konstanta statis `_INTENT_SPEC` (response_validator.py),
--     `_report_map` (command_handler.py), regex `find_parameter` /
--     `find_filters` (query_filter.py), dan enum `CLAUDE_INTENT_SCHEMA`
--     (claude_nlu.py) — sehingga penambahan skenario chat TIDAK butuh
--     deploy ulang.
--   * Semua tabel PG-only; TIDAK di-sync ke Sheet A.
--   * Loader: `src/services/intent_registry.py` (cache TTL 300s +
--     fallback statis bila DB tidak tersedia).
--
-- Keamanan:
--   * `intent_command.handler_class` DIBATASI whitelist literal
--     `_SAFE_HANDLERS` di `intent_registry.py`. Import dinamis ditolak.
--   * `parameter_grammar.pattern` / `filter_grammar.pattern` dibatasi
--     panjang (<= 500) dan diverifikasi ReDoS-safe oleh loader.
--   * `transform` dibatasi whitelist `_SAFE_TRANSFORMS`.
-- ============================================================

-- ------------------------------------------------------------------
-- 23. security.intent — master intent (gantikan _INTENT_SPEC static)
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS intent (
    intent_key      VARCHAR(100) PRIMARY KEY,          -- 'laporan_penjualan'
    claude_schema   VARCHAR(100) UNIQUE,               -- 'REPORT_SALES' | NULL
    command         VARCHAR(100),                      -- 'laporan penjualan' | NULL
    description     TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------
-- 24. security.intent_command — dispatch intent_key → handler
-- ------------------------------------------------------------------
-- `handler_method` dibatasi CHECK constraint. Nilai yang sah (harus
-- konsisten dengan `CommandSpec.invoke()` di intent_registry.py):
--   - 'generate'         → Report.generate(parameter, parameter_type, filters=…)
--   - 'due_window'       → Report.due_window()
--   - 'try_handle_chat'  → Report.try_handle_chat(raw_text)
--   - 'summary'          → Report.summary()
--   - 'unpaid_list'      → Report.unpaid_list()
--   - 'list_due'         → Report.list_due()
CREATE TABLE IF NOT EXISTS intent_command (
    intent_key       VARCHAR(100) PRIMARY KEY
                     REFERENCES security.intent(intent_key) ON DELETE CASCADE,
    handler_class    VARCHAR(255) NOT NULL,            -- dotted path (divalidasi whitelist)
    handler_method   VARCHAR(50)  NOT NULL
                     CHECK (handler_method IN (
                         'generate','due_window','try_handle_chat',
                         'summary','unpaid_list','list_due'
                     )),
    permission_code  VARCHAR(100),                     -- nullable
    params_model     VARCHAR(255),                     -- dotted path Pydantic (opsional)
    extra_kwargs     JSONB NOT NULL DEFAULT '{}'::jsonb,
    audit_required   BOOLEAN NOT NULL DEFAULT FALSE,
    is_active        BOOLEAN NOT NULL DEFAULT TRUE
);

-- ------------------------------------------------------------------
-- 25. security.parameter_grammar — regex → parameter_type
-- ------------------------------------------------------------------
-- `pattern` disimpan sebagai TEXT; `CHECK (length <= 500)` mencegah
-- regex jahat (ReDoS guard tambahan dilakukan oleh loader).
-- `transform` dibatasi whitelist `_SAFE_TRANSFORMS` (identity, upper,
-- lower, zero_pad_2, date_dd_mm_yyyy, month_name_to_mm,
-- month_name_to_mm_yyyy_current).
-- `priority` ascending: kecil = didahulukan (match lebih dulu).
-- `extract_group` = capture group regex yang diambil (default 1).
CREATE TABLE IF NOT EXISTS parameter_grammar (
    grammar_id       BIGSERIAL PRIMARY KEY,
    parameter_type   VARCHAR(50) NOT NULL,
    pattern          TEXT NOT NULL CHECK (length(pattern) <= 500),
    priority         INTEGER NOT NULL DEFAULT 100,
    transform        VARCHAR(50) NOT NULL DEFAULT 'identity',
    extract_group    INTEGER NOT NULL DEFAULT 1,
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    language         VARCHAR(10) NOT NULL DEFAULT 'id',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------
-- 26. security.filter_grammar — regex → filter_key
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS filter_grammar (
    grammar_id       BIGSERIAL PRIMARY KEY,
    filter_key       VARCHAR(50) NOT NULL,
    pattern          TEXT NOT NULL CHECK (length(pattern) <= 500),
    priority         INTEGER NOT NULL DEFAULT 100,
    transform        VARCHAR(50) NOT NULL DEFAULT 'identity',
    extract_group    INTEGER NOT NULL DEFAULT 1,
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================
-- [FIX-INTENT-REGISTRY] 27. security.intent_trigger
--   Sumber: KLARIFIKASI_TRIGGERS di klarifikasi.py
--   Format: keyword → [intent_key, ...]
--   Dipakai oleh klarifikasi.detect_klarifikasi_labels() DB-first.
-- ============================================================
CREATE TABLE IF NOT EXISTS intent_trigger (
    trigger_id   BIGSERIAL PRIMARY KEY,
    keyword      VARCHAR(100) NOT NULL UNIQUE,
    intent_keys  TEXT[] NOT NULL,
    description  TEXT,
    priority     INTEGER NOT NULL DEFAULT 100,
    is_active    BOOLEAN NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================
-- [FIX-INTENT-SYNONYM] 28. security.intent_synonym
--   Memetakan phrase user → intent_key kanonik.
--   Menggantikan hardcode `_INTENT_SYNONYM_MAP` di pipeline.py.
--   INSERT baru = sinonim baru tanpa deploy (reload cache TTL 300s).
-- ============================================================
CREATE TABLE IF NOT EXISTS intent_synonym (
    synonym_id       BIGSERIAL PRIMARY KEY,
    phrase           VARCHAR(100) NOT NULL,
    canonical_intent VARCHAR(100) NOT NULL,
    priority         INTEGER NOT NULL DEFAULT 100,
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (phrase, canonical_intent)
);

-- ============================================================
-- [FIX-INTENT-REGISTRY] MIGRASI DESTRUKTIF
-- ============================================================
-- Backfill `lexicon_candidate` (bila tabel lama masih ada) → lexicon
-- dengan status='PENDING'. Data PENDING yang sudah di-promote
-- sebelumnya (status='APPROVED' di lexicon) TIDAK ditimpa karena
-- `ON CONFLICT (phrase, intent, language) DO NOTHING`.
--
-- Backfill `lexicon_batch` → audit_log (entity_type='LEXICON_DISTILL')
-- agar riwayat run distillation tetap terlacak.
--
-- Terakhir, DROP tabel lama.
--
-- Semua blok di bawah aman untuk:
--   - DB fresh: tabel lama tidak ada → DO block skip; DROP IF EXISTS no-op.
--   - DB existing: tabel lama ada → backfill + DROP.
--   - Re-run: tabel lama sudah tidak ada → semua no-op.
-- ============================================================

-- Backfill PENDING dari lexicon_candidate (bila tabel lama masih ada)
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'security' AND table_name = 'lexicon_candidate'
    ) THEN
        INSERT INTO security.lexicon
            (phrase, intent, operation, entity, action, confidence, priority,
             source, is_active, language, status,
             reviewed_by, reviewed_at, review_note,
             evidence_ids, evidence_count, claude_reason, batch_id, created_at)
        SELECT phrase, intent, operation, entity, action, confidence, 100,
               'DISTILLED', FALSE, language, 'PENDING',
               reviewed_by, reviewed_at, review_note,
               evidence_ids, evidence_count, claude_reason, batch_id, created_at
          FROM security.lexicon_candidate
         WHERE status = 'PENDING'
        ON CONFLICT (phrase, intent, language) DO NOTHING;

        RAISE NOTICE
            'Backfill lexicon_candidate → lexicon: selesai.';
    END IF;
END $$;

-- Backfill riwayat lexicon_batch → audit_log
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'security' AND table_name = 'lexicon_batch'
    ) THEN
        INSERT INTO security.audit_log
            (audit_id, "timestamp", request_id, user_id,
             entity_type, entity_id, action, before_data, after_data,
             reason, ip_address, user_agent)
        SELECT
               substr('AUD-LEXB-' || COALESCE(batch_id, 'unknown'), 1, 50),
               COALESCE(finished_at, started_at, now()),
               COALESCE(batch_id, ''),
               'system',
               'LEXICON_DISTILL',
               COALESCE(batch_id, ''),
               'DISTILL_FINISH',
               '',
               jsonb_build_object(
                   'chat_log_scanned',  chat_log_scanned,
                   'candidate_created', candidate_created,
                   'candidate_skipped', candidate_skipped,
                   'claude_calls',      claude_calls,
                   'claude_tokens_in',  claude_tokens_in,
                   'claude_tokens_out', claude_tokens_out,
                   'last_error',        last_error
               )::text,
               'Migration from lexicon_batch',
               '', ''
          FROM security.lexicon_batch
        ON CONFLICT (audit_id) DO NOTHING;

        RAISE NOTICE
            'Backfill lexicon_batch → audit_log: selesai.';
    END IF;
END $$;

-- Drop tabel lama (CASCADE menghapus index & constraint yang terkait).
DROP TABLE IF EXISTS security.lexicon_candidate CASCADE;
DROP TABLE IF EXISTS security.lexicon_batch     CASCADE;