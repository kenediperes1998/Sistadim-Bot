-- 005_indexes.sql
-- Index hanya untuk 5 tabel yang masih ada di schema transaksi
-- (staging_master, termin, agen, customer, batch). Index untuk

-- ============ SECURITY ============
CREATE INDEX IF NOT EXISTS idx_users_username        ON security.users(username);
CREATE INDEX IF NOT EXISTS idx_users_nomor_whatsapp  ON security.users(nomor_whatsapp);
CREATE INDEX IF NOT EXISTS idx_users_role_id         ON security.users(role_id);
CREATE INDEX IF NOT EXISTS idx_role_permission_role  ON security.role_permission(role_id);
CREATE INDEX IF NOT EXISTS idx_role_permission_perm  ON security.role_permission(permission_id);
CREATE INDEX IF NOT EXISTS idx_user_scope_user       ON security.user_scope(user_id);
CREATE INDEX IF NOT EXISTS idx_request_user          ON security.request(user_id);
CREATE INDEX IF NOT EXISTS idx_output_request        ON security.output(request_id);
CREATE INDEX IF NOT EXISTS idx_chat_log_user         ON security.chat_log(user_id);
CREATE INDEX IF NOT EXISTS idx_chat_log_request      ON security.chat_log(request_id);
CREATE INDEX IF NOT EXISTS idx_user_role_user        ON security.user_role(user_id);
CREATE INDEX IF NOT EXISTS idx_user_role_role        ON security.user_role(role_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_user        ON security.audit_log(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_timestamp   ON security.audit_log("timestamp");
-- [FIX-INTENT-REGISTRY] Index trigger aktif (lookup by keyword).
CREATE INDEX IF NOT EXISTS idx_intent_trigger_active
    ON security.intent_trigger (priority)
    WHERE is_active = TRUE;

-- [FIX-INTENT-REGISTRY] Index intent_command aktif.
CREATE INDEX IF NOT EXISTS idx_intent_command_active
    ON security.intent_command (intent_key)
    WHERE is_active = TRUE;

CREATE INDEX IF NOT EXISTS idx_intent_synonym_active
    ON security.intent_synonym (priority)
    WHERE is_active = TRUE;

CREATE INDEX IF NOT EXISTS idx_chat_log_pending_lexicon
    ON security.chat_log (lexicon_processed_at, "timestamp")
    WHERE lexicon_processed_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_lexicon_active_intent
    ON security.lexicon (is_active, intent, priority DESC);

CREATE INDEX IF NOT EXISTS idx_lexicon_phrase_trgm
    ON security.lexicon USING gin (phrase gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_lexicon_active_approved
    ON security.lexicon (is_active, status, priority DESC)
    WHERE is_active = TRUE AND status = 'APPROVED';

CREATE INDEX IF NOT EXISTS idx_lexicon_pending_review
    ON security.lexicon (status, confidence DESC)
    WHERE status = 'PENDING';

CREATE INDEX IF NOT EXISTS idx_intent_active
    ON security.intent (is_active)
    WHERE is_active = TRUE;

CREATE INDEX IF NOT EXISTS idx_parameter_grammar_active
    ON security.parameter_grammar (language, priority)
    WHERE is_active = TRUE;

CREATE INDEX IF NOT EXISTS idx_filter_grammar_active
    ON security.filter_grammar (priority)
    WHERE is_active = TRUE;

CREATE INDEX IF NOT EXISTS idx_interaction_error_log_pending
    ON security.interaction_error_log (status, created_at ASC)
    WHERE status = 'PENDING';

CREATE INDEX IF NOT EXISTS idx_interaction_error_log_request
    ON security.interaction_error_log (request_id);

CREATE INDEX IF NOT EXISTS idx_interaction_error_log_user
    ON security.interaction_error_log (user_id, created_at DESC);

-- ============ TRANSAKSI — 5 entitas ============
-- termin
CREATE INDEX IF NOT EXISTS idx_termin_kode ON transaksi.termin(kode);
CREATE INDEX IF NOT EXISTS idx_termin_hari ON transaksi.termin(hari);

-- agen (kolom fisik = termin_hari)
CREATE INDEX IF NOT EXISTS idx_agen_termin_hari ON transaksi.agen(termin_hari);
CREATE INDEX IF NOT EXISTS idx_agen_nama        ON transaksi.agen(nama_agen);

-- customer
CREATE INDEX IF NOT EXISTS idx_customer_nama ON transaksi.customer(nama_customer);

-- batch (kolom fisik baru: nama_agen, nama_customer, seq, total)
CREATE INDEX IF NOT EXISTS idx_batch_termin_hari ON transaksi.batch(termin_hari);
CREATE INDEX IF NOT EXISTS idx_batch_periode     ON transaksi.batch(tanggal_mulai, tanggal_selesai);
CREATE INDEX IF NOT EXISTS idx_batch_agen        ON transaksi.batch(nama_agen);
CREATE INDEX IF NOT EXISTS idx_batch_customer    ON transaksi.batch(nama_customer);
CREATE INDEX IF NOT EXISTS idx_batch_seq         ON transaksi.batch(seq);

-- staging_master
CREATE INDEX IF NOT EXISTS idx_staging_master_tanggal   ON transaksi.staging_master(tanggal);
CREATE INDEX IF NOT EXISTS idx_staging_master_agen      ON transaksi.staging_master(nama_agen);
CREATE INDEX IF NOT EXISTS idx_staging_master_customer  ON transaksi.staging_master(nama_customer);
-- [FOKUS A] Index kolom penghubung batch
CREATE INDEX IF NOT EXISTS idx_staging_master_batch_id
    ON transaksi.staging_master(batch_id);

-- ============ OPERASIONAL ============
CREATE INDEX IF NOT EXISTS idx_produksi_tanggal    ON operasional.produksi(tanggal);
CREATE INDEX IF NOT EXISTS idx_produksi_shift      ON operasional.produksi(shift);
CREATE INDEX IF NOT EXISTS idx_produksi_produk     ON operasional.produksi(nama_produk);
CREATE INDEX IF NOT EXISTS idx_cctv_mobil          ON operasional.cctv(mobil);
CREATE INDEX IF NOT EXISTS idx_cctv_produk         ON operasional.cctv(nama_produk);
CREATE INDEX IF NOT EXISTS idx_pengiriman_tanggal  ON operasional.pengiriman(tanggal);
CREATE INDEX IF NOT EXISTS idx_pengiriman_mobil    ON operasional.pengiriman(mobil);
CREATE INDEX IF NOT EXISTS idx_pengiriman_produk   ON operasional.pengiriman(nama_produk);
CREATE INDEX IF NOT EXISTS idx_riject_tanggal      ON operasional.riject(tanggal);
CREATE INDEX IF NOT EXISTS idx_riject_mobil        ON operasional.riject(mobil);
CREATE INDEX IF NOT EXISTS idx_riject_produk       ON operasional.riject(nama_produk);