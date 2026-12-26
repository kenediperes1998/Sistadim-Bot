-- 008_sync_triggers.sql
-- Trigger generik: setiap INSERT/UPDATE/DELETE pada tabel yang
-- terdaftar di sync.table_keys menulis baris ke sync.outbox.
-- Anti-loop: trigger NO-OP bila current_setting('sync.origin') = 'SHEETS'.
-- Tambahan: trigger NO-OP bila read_only = TRUE.

CREATE OR REPLACE FUNCTION sync.enqueue_outbox()
RETURNS TRIGGER AS $$
DECLARE
    v_origin TEXT;
    v_key_cols TEXT[];
    v_read_only BOOLEAN;
    v_key JSONB := '{}'::jsonb;
    v_payload JSONB;
    v_op TEXT;
    v_row JSONB;
    v_col TEXT;
BEGIN
    v_origin := COALESCE(current_setting('sync.origin', true), '');
    IF v_origin = 'SHEETS' THEN
        RETURN COALESCE(NEW, OLD);
    END IF;

    SELECT key_columns, read_only
      INTO v_key_cols, v_read_only
      FROM sync.table_keys
     WHERE schema_name = TG_TABLE_SCHEMA AND table_name = TG_TABLE_NAME;

    IF v_key_cols IS NULL THEN
        RETURN COALESCE(NEW, OLD);
    END IF;

    IF v_read_only THEN
        RETURN COALESCE(NEW, OLD);
    END IF;

    IF TG_OP = 'DELETE' THEN
        v_op := 'DELETE';
        v_row := to_jsonb(OLD);
        v_payload := jsonb_build_object('old', v_row);
    ELSIF TG_OP = 'UPDATE' THEN
        v_op := 'UPDATE';
        v_row := to_jsonb(NEW);
        v_payload := jsonb_build_object('new', v_row, 'old', to_jsonb(OLD));
    ELSE
        v_op := 'INSERT';
        v_row := to_jsonb(NEW);
        v_payload := jsonb_build_object('new', v_row);
    END IF;

    FOREACH v_col IN ARRAY v_key_cols LOOP
        v_key := v_key || jsonb_build_object(v_col, v_row -> v_col);
    END LOOP;

    INSERT INTO sync.outbox(schema_name, table_name, op, key_json, payload)
    VALUES (TG_TABLE_SCHEMA, TG_TABLE_NAME, v_op, v_key, v_payload);

    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

DO $$
DECLARE
    r RECORD;
BEGIN
    INSERT INTO sync.table_keys (schema_name, table_name, key_columns, sheet_name, source, read_only) VALUES
        -- A — tabel yang ditulis API → read_only=FALSE
        ('security',    'users',            ARRAY['user_id'],                                          'dB_users',      'A', FALSE),
        ('security',    'user_role',        ARRAY['user_role_id'],                                     'dB_user_role',  'A', FALSE),
        ('security',    'audit_log',        ARRAY['audit_id'],                                         'dB_audit_log',  'A', FALSE),
        ('security',    'request',          ARRAY['request_id'],                                       'dB_request',    'A', FALSE),
        ('security',    'output',           ARRAY['output_id'],                                        'dB_output',     'A', FALSE),
        ('security',    'chat_log',         ARRAY['chat_log_id'],                                      'dB_chat_log',   'A', FALSE),

        -- A — tabel master & dokumentasi/config → read_only=TRUE
        ('security',    'role',             ARRAY['role_id'],                                          'dB_role',       'A', TRUE),
        ('security',    'permission',       ARRAY['permission_id'],                                    'dB_permission', 'A', TRUE),
        ('security',    'role_permission',  ARRAY['role_permission_id'],                               'dB_role_permission','A', TRUE),
        ('security',    'user_scope',       ARRAY['scope_id'],                                         'dB_user_scope', 'A', TRUE),
        ('security',    'setting',          ARRAY['setting_id'],                                       'dB_setting',    'A', TRUE),
        ('security',    'reference',        ARRAY['reference_id'],                                     'dB_reference',  'A', TRUE),
        ('security',    'action_matrix',    ARRAY['role_id','module','action','permission_id'],        'dB_action_matrix', 'A', TRUE),
        ('security',    'api_action',       ARRAY['module','action'],                                  'dB_api_action', 'A', TRUE),
        ('security',    'security_model',   ARRAY['component'],                                        'dB_security_model','A', TRUE),
        ('security',    'import_mapping',   ARRAY['source_sheet','source_field','final_table','final_field'], 'dB_import_mapping','A', TRUE),
        ('security',    'data_dictionary',  ARRAY['table','field'],                                    'dB_data_dictionary','A', TRUE),
        ('security',    'constraint',       ARRAY['constraint_id'],                                    'dB_constraint', 'A', TRUE),
        ('security',    'source_registry',  ARRAY['source_code'],                                      'dB_source_registry','A', TRUE),
        ('security',    'intent_pattern',   ARRAY['phrase','intent'],                                  'dB_intent_pattern','A', TRUE),

        -- [FIX-LEXICON-LEARNING] Tabel lexicon* TIDAK didaftarkan di sini
        -- dengan sengaja. Lihat header docstring.

        -- B — transaksi (FOKUS A: hanya 5 entitas fisik)
        ('transaksi', 'termin',          ARRAY['termin_id'],      'Termin',       'B', TRUE),
        ('transaksi', 'batch',           ARRAY['batch_id'],       'batch',        'B', TRUE),
        ('transaksi', 'agen',            ARRAY['agen_id'],        'Agen',         'B', TRUE),
        ('transaksi', 'customer',        ARRAY['customer_id'],    'Customer',     'B', TRUE),
        ('transaksi', 'staging_master',  ARRAY['master_id'],      'Master',       'B', TRUE),

        -- C — operasional (read_only = TRUE)
        ('operasional', 'produksi',         ARRAY['tanggal','shift','nama_produk'],                    '__C_SHIFT__',   'C', TRUE),
        ('operasional', 'cctv',             ARRAY['_source_sheet','mobil','supir_kenek','nama_produk'],'__C_SHIFT__',   'C', TRUE),
        ('operasional', 'pengiriman',       ARRAY['tanggal','shift','mobil','supir_kenek','nama_produk'], '__C_SHIFT__', 'C', TRUE),
        ('operasional', 'riject',           ARRAY['tanggal','shift','mobil','keterangan','nama_produk'], '__C_SHIFT__', 'C', TRUE)
    ON CONFLICT (schema_name, table_name) DO UPDATE SET
        key_columns = EXCLUDED.key_columns,
        sheet_name  = EXCLUDED.sheet_name,
        source      = EXCLUDED.source,
        read_only   = EXCLUDED.read_only;

    -- [FOKUS A] Hanya pasang trigger untuk tabel yang benar-benar ada.
    FOR r IN
        SELECT tk.schema_name, tk.table_name
          FROM sync.table_keys tk
          JOIN information_schema.tables t
            ON t.table_schema = tk.schema_name
           AND t.table_name   = tk.table_name
           AND t.table_type   = 'BASE TABLE'
    LOOP
        EXECUTE format(
            'DROP TRIGGER IF EXISTS trg_sync_outbox ON %I.%I',
            r.schema_name, r.table_name
        );
        EXECUTE format(
            'CREATE TRIGGER trg_sync_outbox '
            'AFTER INSERT OR UPDATE OR DELETE ON %I.%I '
            'FOR EACH ROW EXECUTE FUNCTION sync.enqueue_outbox()',
            r.schema_name, r.table_name
        );
    END LOOP;
END $$;