-- 009_sync_columns.sql
-- Melengkapi kolom bantu sync (_sync_updated_at, _sync_hash, _sync_origin)
-- untuk semua tabel target sync engine.

-- ============================================================
-- SECURITY (safety net; idempotent)
-- ============================================================
ALTER TABLE security.users
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.role
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.permission
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.role_permission
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.user_role
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.user_scope
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.audit_log
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.request
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.output
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.chat_log
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.setting
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

ALTER TABLE security.reference
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT,
    ADD COLUMN IF NOT EXISTS _sync_origin     TEXT;

-- ============================================================
-- TRANSAKSI (FOKUS A — hanya 5 entitas fisik)
-- ============================================================
ALTER TABLE transaksi.termin
    ADD COLUMN IF NOT EXISTS _sync_origin TEXT;

ALTER TABLE transaksi.batch
    ADD COLUMN IF NOT EXISTS _sync_origin TEXT;

ALTER TABLE transaksi.agen
    ADD COLUMN IF NOT EXISTS _sync_origin TEXT;

ALTER TABLE transaksi.customer
    ADD COLUMN IF NOT EXISTS _sync_origin TEXT;

ALTER TABLE transaksi.staging_master
    ADD COLUMN IF NOT EXISTS _sync_origin TEXT;

-- ============================================================
-- OPERASIONAL
-- ============================================================
ALTER TABLE operasional.produksi
    ADD COLUMN IF NOT EXISTS _sync_origin TEXT;

ALTER TABLE operasional.cctv
    ADD COLUMN IF NOT EXISTS _sync_origin TEXT;

ALTER TABLE operasional.pengiriman
    ADD COLUMN IF NOT EXISTS _sync_origin TEXT;

ALTER TABLE operasional.riject
    ADD COLUMN IF NOT EXISTS _sync_origin TEXT;