-- 004_operasional_tables.sql

SET search_path TO operasional, public;

-- produksi
CREATE TABLE IF NOT EXISTS produksi (
    tanggal           DATE,
    shift             VARCHAR(10),
    nama_produk       VARCHAR(100),
    satuan            VARCHAR(20),
    stok_awal         NUMERIC(18,2),
    m1                NUMERIC(18,2),
    m2                NUMERIC(18,2),
    m3                NUMERIC(18,2),
    jumlah            NUMERIC(18,2),
    pengambilan_mobil NUMERIC(18,2),
    stok_akhir        NUMERIC(18,2),
    catatan           TEXT
);

-- cctv
CREATE TABLE IF NOT EXISTS cctv (
    mobil          VARCHAR(50),
    supir_kenek    VARCHAR(100),
    nama_produk    VARCHAR(100),
    qty_pengiriman NUMERIC(18,2),
    qty_cctv       NUMERIC(18,2),
    selisih        NUMERIC(18,2),
    status         VARCHAR(20),
    validated_by   VARCHAR(50),
    validated_at   TIMESTAMPTZ,
    catatan        TEXT
);

-- pengiriman
CREATE TABLE IF NOT EXISTS pengiriman (
    tanggal      DATE,
    shift        VARCHAR(10),
    mobil        VARCHAR(50),
    supir_kenek  VARCHAR(100),
    nama_produk  VARCHAR(100),
    qty          NUMERIC(18,2),
    selisih      NUMERIC(18,2),
    catatan      TEXT
);

-- Riject
-- [AUDIT-FIX SQL-06] Kolom `jam` diubah ke TEXT.
CREATE TABLE IF NOT EXISTS riject (
    tanggal      DATE,
    shift        VARCHAR(10),
    mobil        VARCHAR(50),
    supir_kenek  VARCHAR(100),
    keterangan   TEXT,
    rit          NUMERIC(18,2),
    jam          TEXT,
    nama_produk  VARCHAR(100),
    jumlah       NUMERIC(18,2),
    catatan      TEXT
);

-- ============================================================
-- _source_sheet — nama sheet fisik C "<DD> <SHIFT>"
-- ============================================================
-- Blok ALTER idempotent: aman dijalankan ulang pada database yang
-- sudah memiliki tabel dari run sebelumnya.
-- ============================================================

ALTER TABLE operasional.produksi    ADD COLUMN IF NOT EXISTS _source_sheet TEXT;
ALTER TABLE operasional.cctv        ADD COLUMN IF NOT EXISTS _source_sheet TEXT;
ALTER TABLE operasional.pengiriman  ADD COLUMN IF NOT EXISTS _source_sheet TEXT;
ALTER TABLE operasional.riject      ADD COLUMN IF NOT EXISTS _source_sheet TEXT;

CREATE INDEX IF NOT EXISTS idx_produksi_source_sheet    ON operasional.produksi(_source_sheet);
CREATE INDEX IF NOT EXISTS idx_cctv_source_sheet        ON operasional.cctv(_source_sheet);
CREATE INDEX IF NOT EXISTS idx_pengiriman_source_sheet  ON operasional.pengiriman(_source_sheet);
CREATE INDEX IF NOT EXISTS idx_riject_source_sheet      ON operasional.riject(_source_sheet);

-- ============================================================
-- _row_id — identitas baris stabil untuk PK
-- ============================================================
-- [AUDIT-FIX SQL-08] Tabel operasional juga diberikan PK surrogat
-- konsisten dengan tabel transaksi.
-- ============================================================

ALTER TABLE operasional.produksi    ADD COLUMN IF NOT EXISTS _row_id BIGSERIAL;
ALTER TABLE operasional.cctv        ADD COLUMN IF NOT EXISTS _row_id BIGSERIAL;
ALTER TABLE operasional.pengiriman  ADD COLUMN IF NOT EXISTS _row_id BIGSERIAL;
ALTER TABLE operasional.riject      ADD COLUMN IF NOT EXISTS _row_id BIGSERIAL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'pk_produksi' AND conrelid = 'operasional.produksi'::regclass
    ) THEN
        ALTER TABLE operasional.produksi ADD CONSTRAINT pk_produksi PRIMARY KEY (_row_id);
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'pk_cctv' AND conrelid = 'operasional.cctv'::regclass
    ) THEN
        ALTER TABLE operasional.cctv ADD CONSTRAINT pk_cctv PRIMARY KEY (_row_id);
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'pk_pengiriman' AND conrelid = 'operasional.pengiriman'::regclass
    ) THEN
        ALTER TABLE operasional.pengiriman ADD CONSTRAINT pk_pengiriman PRIMARY KEY (_row_id);
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'pk_riject' AND conrelid = 'operasional.riject'::regclass
    ) THEN
        ALTER TABLE operasional.riject ADD CONSTRAINT pk_riject PRIMARY KEY (_row_id);
    END IF;
END $$;