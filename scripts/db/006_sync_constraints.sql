-- 006_sync_constraints.sql
-- Constraint & kolom bantu sync hanya untuk 5 tabel
-- (staging_master, termin, agen, customer, batch).

-- ============ TRANSAKSI — 5 entitas ============
-- Kolom bantu sinkronisasi hanya untuk tabel yang masih ada.
ALTER TABLE transaksi.staging_master
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT;

ALTER TABLE transaksi.termin
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT;

ALTER TABLE transaksi.agen
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT;

ALTER TABLE transaksi.customer
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT;

ALTER TABLE transaksi.batch
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT;

-- ============ OPERASIONAL ============
ALTER TABLE operasional.cctv DROP CONSTRAINT IF EXISTS uq_cctv_key;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_cctv_key'
          AND conrelid = 'operasional.cctv'::regclass
    ) THEN
        ALTER TABLE operasional.cctv
            ADD CONSTRAINT uq_cctv_key
            UNIQUE (_source_sheet, mobil, supir_kenek, nama_produk);
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_produksi_key'
          AND conrelid = 'operasional.produksi'::regclass
    ) THEN
        ALTER TABLE operasional.produksi
            ADD CONSTRAINT uq_produksi_key
            UNIQUE (tanggal, shift, nama_produk);
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_pengiriman_key'
          AND conrelid = 'operasional.pengiriman'::regclass
    ) THEN
        ALTER TABLE operasional.pengiriman
            ADD CONSTRAINT uq_pengiriman_key
            UNIQUE (tanggal, shift, mobil, supir_kenek, nama_produk);
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_riject_key'
          AND conrelid = 'operasional.riject'::regclass
    ) THEN
        ALTER TABLE operasional.riject
            ADD CONSTRAINT uq_riject_key
            UNIQUE (tanggal, shift, mobil, keterangan, nama_produk);
    END IF;
END $$;

ALTER TABLE operasional.produksi
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT;

ALTER TABLE operasional.cctv
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT;

ALTER TABLE operasional.pengiriman
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT;

ALTER TABLE operasional.riject
    ADD COLUMN IF NOT EXISTS _sync_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS _sync_hash       TEXT;