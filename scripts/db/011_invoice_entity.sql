-- scripts/db/011_invoice_entity.sql
-- Invoice sebagai entitas first-class (prompt_editable_invoice.txt)
--
-- [C.1] Basis data-driven:
--   * Relasi 1:1 ke `transaksi.batch` via FK `batch_id`.
--     Format invoice_id = batch_summary.no_inv = "INV/<customer>/<seq>".
--   * AUTO status bersumber dari `batch_summary.total_invoice` dan
--     `batch_summary.total_pembayaran` (kolom existing, bukan asumsi).
--   * MANUAL status = override operator (hanya LUNAS, wajib reason).
--   * Audit perubahan status/tanggal di `invoice_status_history`.
--
-- [C.2] `config_snapshot_id` NULLABLE karena sistem `config_snapshot`
--       belum ada di codebase. Placeholder sampai sistem tersebut dibangun.

SET search_path TO transaksi, public;

CREATE TABLE IF NOT EXISTS invoice (
    invoice_id           TEXT PRIMARY KEY,
    batch_id             TEXT REFERENCES transaksi.batch(batch_id)
                              ON DELETE CASCADE,

    agen_nama            TEXT NOT NULL,
    nama_customer        TEXT,

    -- Rentang tanggal — BISA DIEDIT
    tanggal_mulai        DATE,
    tanggal_selesai      DATE,

    -- Config yang dipakai saat invoice dibuat (frozen)
    -- [C.2] NULLABLE — sistem config_snapshot belum ada di codebase.
    config_snapshot_id   BIGINT,
    termin_hari          INT NOT NULL,
    batching_is_calendar BOOLEAN NOT NULL DEFAULT FALSE,

    total                NUMERIC(18,2) NOT NULL DEFAULT 0,

    -- Status pembayaran
    status_pembayaran    VARCHAR(20) NOT NULL DEFAULT 'BELUM_BAYAR',
    status_source        VARCHAR(10) NOT NULL DEFAULT 'AUTO',
    total_dibayar        NUMERIC(18,2) NOT NULL DEFAULT 0,

    state                VARCHAR(20) NOT NULL DEFAULT 'DRAFT',

    -- Audit
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by           TEXT NOT NULL,
    updated_at           TIMESTAMPTZ,
    updated_by           TEXT,
    confirmed_at         TIMESTAMPTZ,
    confirmed_by         TEXT,
    locked_at            TIMESTAMPTZ,
    locked_by            TEXT,

    CONSTRAINT chk_invoice_state CHECK (
        state IN ('DRAFT','ADJUSTED','CONFIRMED','LOCKED')
    ),
    CONSTRAINT chk_invoice_status CHECK (
        status_pembayaran IN (
            'BELUM_BAYAR','KURANG_BAYAR','LUNAS','LEBIH_BAYAR'
        )
    ),
    CONSTRAINT chk_invoice_source CHECK (
        status_source IN ('AUTO','MANUAL')
    ),
    CONSTRAINT chk_invoice_dates CHECK (
        tanggal_mulai IS NULL OR tanggal_selesai IS NULL
        OR tanggal_mulai <= tanggal_selesai
    )
);

CREATE INDEX IF NOT EXISTS idx_invoice_batch
    ON transaksi.invoice(batch_id);
CREATE INDEX IF NOT EXISTS idx_invoice_agen_state
    ON transaksi.invoice(agen_nama, state);
CREATE INDEX IF NOT EXISTS idx_invoice_dates
    ON transaksi.invoice(agen_nama, nama_customer,
                         tanggal_mulai, tanggal_selesai)
    WHERE state <> 'DRAFT';
CREATE INDEX IF NOT EXISTS idx_invoice_pending_confirm
    ON transaksi.invoice(agen_nama, created_at)
    WHERE state IN ('DRAFT','ADJUSTED');


CREATE TABLE IF NOT EXISTS invoice_status_history (
    history_id    BIGSERIAL PRIMARY KEY,
    invoice_id    TEXT NOT NULL
                  REFERENCES transaksi.invoice(invoice_id) ON DELETE CASCADE,
    changed_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    changed_by    TEXT NOT NULL,
    change_kind   VARCHAR(30) NOT NULL,
    old_status    VARCHAR(20),
    new_status    VARCHAR(20),
    old_source    VARCHAR(10),
    new_source    VARCHAR(10),
    old_start     DATE,
    new_start     DATE,
    old_end       DATE,
    new_end       DATE,
    reason        TEXT
);

CREATE INDEX IF NOT EXISTS idx_invoice_history_invoice
    ON transaksi.invoice_status_history(invoice_id, changed_at DESC);


-- ============================================================
-- Trigger: proteksi DELETE batch yang masih terikat CONFIRMED/LOCKED
-- ============================================================
-- Alasan (prompt): "Re-run batching tidak menyentuh invoice yang
-- sudah CONFIRMED". Trigger memblokir DELETE batch secara eksplisit
-- agar invariant terjaga meski ada pemanggil lain di masa depan.
CREATE OR REPLACE FUNCTION transaksi.prevent_frozen_batch_delete()
RETURNS TRIGGER AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM transaksi.invoice
         WHERE batch_id = OLD.batch_id
           AND state IN ('CONFIRMED','LOCKED')
    ) THEN
        RAISE EXCEPTION
            'Batch % memiliki invoice CONFIRMED/LOCKED; tidak dapat dihapus',
            OLD.batch_id;
    END IF;
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_prevent_frozen_batch_delete ON transaksi.batch;
CREATE TRIGGER trg_prevent_frozen_batch_delete
    BEFORE DELETE ON transaksi.batch
    FOR EACH ROW EXECUTE FUNCTION transaksi.prevent_frozen_batch_delete();


-- ============================================================
-- View: invoice yang perlu CONFIRM (kriteria 5)
-- ============================================================
CREATE OR REPLACE VIEW invoice_pending_confirm AS
SELECT invoice_id, agen_nama, nama_customer,
       tanggal_mulai, tanggal_selesai,
       total, total_dibayar, status_pembayaran, status_source, state,
       created_at, created_by
  FROM transaksi.invoice
 WHERE state IN ('DRAFT','ADJUSTED')
 ORDER BY created_at ASC;