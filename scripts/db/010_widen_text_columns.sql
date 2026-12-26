-- 010_widen_text_columns.sql
-- Perlebar kolom VARCHAR yang menyimpan WhatsApp JID / request_id
-- agar tidak overflow saat sync dari Spreadsheet A.
--

SET search_path TO security, public;

-- ---------------------------------------------------------------
-- Helper: loop terpadu untuk 5 kolom yang ditargetkan.
-- ---------------------------------------------------------------
DO $$
DECLARE
    rec RECORD;
    current_len INTEGER;
    target_len  INTEGER := 255;
BEGIN
    FOR rec IN
        SELECT * FROM (VALUES
            ('request',   'request_id'),
            ('output',    'request_id'),
            ('chat_log',  'request_id'),
            ('chat_log',  'message_id'),
            ('audit_log', 'request_id')
        ) AS t(table_name, column_name)
    LOOP
        SELECT character_maximum_length
          INTO current_len
          FROM information_schema.columns
         WHERE table_schema = 'security'
           AND table_name   = rec.table_name
           AND column_name  = rec.column_name;

        -- Jika kolom tidak ada (mis. skema sangat lama), skip dengan aman.
        IF current_len IS NULL THEN
            RAISE NOTICE
                'Skip security.%.% (kolom tidak ditemukan)',
                rec.table_name, rec.column_name;
            CONTINUE;
        END IF;

        -- Jika sudah >= target, tidak perlu ALTER (hindari table rewrite).
        IF current_len >= target_len THEN
            RAISE NOTICE
                'Skip security.%.% (sudah VARCHAR(%), target=%)',
                rec.table_name, rec.column_name,
                current_len, target_len;
            CONTINUE;
        END IF;

        -- Perlebar kolom.
        EXECUTE format(
            'ALTER TABLE security.%I ALTER COLUMN %I TYPE VARCHAR(%s)',
            rec.table_name, rec.column_name, target_len
        );
        RAISE NOTICE
            'Widen security.%.% dari VARCHAR(%) ke VARCHAR(%)',
            rec.table_name, rec.column_name,
            current_len, target_len;
    END LOOP;
END$$;

-- ---------------------------------------------------------------
-- Catatan operasional:
--   - ALTER COLUMN TYPE VARCHAR(255) memerlukan ACCESS EXCLUSIVE lock
--     singkat; jalankan di jendela maintenance bila tabel besar.
--   - Untuk aplikasi yang berjalan (FastAPI), gunakan
--     `SET statement_timeout = '30s';` bila perlu membatasi durasi.
-- ---------------------------------------------------------------