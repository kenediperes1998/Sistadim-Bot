-- 007_sync_infrastructure.sql
-- Infrastruktur sinkronisasi: outbox, processed_keys, conflict_log,

CREATE SCHEMA IF NOT EXISTS sync;

-- ============================================================
-- sync.table_keys : peta kolom logical key per tabel
-- ============================================================
CREATE TABLE IF NOT EXISTS sync.table_keys (
    schema_name   TEXT NOT NULL,
    table_name    TEXT NOT NULL,
    key_columns   TEXT[] NOT NULL,
    sheet_name    TEXT NOT NULL,
    source        TEXT NOT NULL,
    read_only     BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (schema_name, table_name)
);

-- ============================================================
-- sync.outbox : antrean perubahan PG → Sheets
-- ============================================================
CREATE TABLE IF NOT EXISTS sync.outbox (
    id              BIGSERIAL PRIMARY KEY,
    schema_name     TEXT NOT NULL,
    table_name      TEXT NOT NULL,
    op              TEXT NOT NULL CHECK (op IN ('INSERT','UPDATE','DELETE')),
    key_json        JSONB NOT NULL,
    payload         JSONB NOT NULL,
    origin          TEXT NOT NULL DEFAULT 'PG',
    status          TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK (status IN ('PENDING','IN_FLIGHT','DONE','FAILED','DEAD')),
    tries           INTEGER NOT NULL DEFAULT 0,
    next_try_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_error      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    request_id      UUID NOT NULL DEFAULT gen_random_uuid()
);

CREATE INDEX IF NOT EXISTS idx_outbox_status_next_try
    ON sync.outbox (status, next_try_at)
    WHERE status IN ('PENDING','FAILED');

CREATE INDEX IF NOT EXISTS idx_outbox_table
    ON sync.outbox (schema_name, table_name);

CREATE INDEX IF NOT EXISTS idx_outbox_status_only
    ON sync.outbox (status);

-- ============================================================
-- sync.processed_keys : idempotency dedup
-- ============================================================
CREATE TABLE IF NOT EXISTS sync.processed_keys (
    key_hash    TEXT NOT NULL,
    direction   TEXT NOT NULL CHECK (direction IN ('PULL','PUSH')),
    revision    TEXT NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (key_hash, direction, revision)
);

CREATE INDEX IF NOT EXISTS idx_processed_keys_age
    ON sync.processed_keys (processed_at);

-- ============================================================
-- sync.sheet_state : tracking revisi & push terakhir
-- ============================================================
CREATE TABLE IF NOT EXISTS sync.sheet_state (
    source          TEXT NOT NULL,
    sheet_name      TEXT NOT NULL,
    revision_token  TEXT,
    last_pull_at    TIMESTAMPTZ,
    last_push_at    TIMESTAMPTZ,
    last_error      TEXT,
    PRIMARY KEY (source, sheet_name)
);

-- ============================================================
-- sync.conflict_log : jejak konflik LWW
-- ============================================================
CREATE TABLE IF NOT EXISTS sync.conflict_log (
    id              BIGSERIAL PRIMARY KEY,
    schema_name     TEXT NOT NULL,
    table_name      TEXT NOT NULL,
    key_json        JSONB NOT NULL,
    winner          TEXT NOT NULL CHECK (winner IN ('PG','SHEETS')),
    pg_updated_at   TIMESTAMPTZ,
    sheets_updated_at TIMESTAMPTZ,
    pg_hash         TEXT,
    sheets_hash     TEXT,
    decided_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_conflict_table_time
    ON sync.conflict_log (schema_name, table_name, decided_at DESC);

-- ============================================================
-- sync.metrics (view)
-- ============================================================
CREATE OR REPLACE VIEW sync.metrics AS
SELECT
    (SELECT count(*) FROM sync.outbox WHERE status='PENDING')   AS outbox_pending,
    (SELECT count(*) FROM sync.outbox WHERE status='IN_FLIGHT') AS outbox_inflight,
    (SELECT count(*) FROM sync.outbox WHERE status='FAILED')    AS outbox_failed,
    (SELECT count(*) FROM sync.outbox WHERE status='DEAD')      AS outbox_dead,
    (SELECT count(*) FROM sync.conflict_log
       WHERE decided_at > now() - interval '1 hour')            AS conflicts_last_hour,
    (SELECT count(*) FROM sync.sheet_state)                     AS sheets_tracked,
    (SELECT max(last_push_at) FROM sync.sheet_state)            AS last_push_at,
    (SELECT max(last_pull_at) FROM sync.sheet_state)            AS last_pull_at,
    now()                                                       AS sampled_at;