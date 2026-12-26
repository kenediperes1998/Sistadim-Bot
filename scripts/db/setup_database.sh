#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# setup_database.sh
# Drop, create, dan apply semua file SQL (001 s/d 010).
#
# Urutan migrasi (JANGAN diubah tanpa alasan):
#   001_init_schema.sql              → CREATE SCHEMA security/transaksi/operasional
#   002_security_tables.sql          → tabel A (security.*)
#   003_transaksi_tables.sql         → tabel B (transaksi.*) + kolom batch_id,
#                                       derivasi_state, view v_ledger_b
#   004_operasional_tables.sql       → tabel C (operasional.*)
#   005_indexes.sql                  → index dasar (termasuk idx_staging_master_batch_id)
#   006_sync_constraints.sql         → UNIQUE key + _sync_updated_at + _sync_hash
#   007_sync_infrastructure.sql      → schema sync.* + outbox + processed_keys
#   008_sync_triggers.sql            → trigger outbox (anti-loop, read_only)
#   009_sync_columns.sql             → kolom _sync_* untuk security.* dan _sync_origin
#   010_widen_text_columns.sql       → pelebaran kolom request_id / message_id
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ -f "${SCRIPT_DIR}/.env" ]]; then
  ENV_FILE="${SCRIPT_DIR}/.env"
elif [[ -f "${SCRIPT_DIR}/scripts/db/.env" ]]; then
  ENV_FILE="${SCRIPT_DIR}/scripts/db/.env"
elif [[ -f "${SCRIPT_DIR}/../.env" ]]; then
  ENV_FILE="${SCRIPT_DIR}/../.env"
else
  echo "ERROR: File .env tidak ditemukan."
  exit 1
fi

echo "==> Membaca konfigurasi dari: $ENV_FILE"
set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"
DB_NAME="${DB_NAME:-erp_sistadim}"
DB_USER="${DB_USER:-erp_admin}"
DB_PASSWORD="${DB_PASSWORD:-}"
ADMIN_DB="${ADMIN_DB:-postgres}"

export PGPASSWORD="$DB_PASSWORD"

echo "==> Target database : $DB_NAME"
echo "==> Host            : $DB_HOST:$DB_PORT"
echo "==> User            : $DB_USER"

resolve_admin_db() {
  local candidates=("$ADMIN_DB" "postgres" "template1")
  local db
  for db in "${candidates[@]}"; do
    if psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$db" \
         -c "SELECT 1" >/dev/null 2>&1; then
      echo "$db"
      return 0
    fi
  done
  return 1
}

if ! ADMIN_DB_RESOLVED=$(resolve_admin_db); then
  echo "ERROR: Tidak bisa terhubung ke database admin manapun (coba: $ADMIN_DB, postgres, template1)."
  exit 3
fi
ADMIN_DB="$ADMIN_DB_RESOLVED"
echo "==> Admin DB        : $ADMIN_DB"

echo "==> Drop database lama (jika ada)..."
psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$ADMIN_DB" -v ON_ERROR_STOP=1 \
  -c "SELECT pg_terminate_backend(pid)
        FROM pg_stat_activity
       WHERE datname = '$DB_NAME'
         AND pid <> pg_backend_pid();"

psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$ADMIN_DB" -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS \"$DB_NAME\";"

echo "==> Create database baru: $DB_NAME"
psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$ADMIN_DB" -v ON_ERROR_STOP=1 \
  -c "CREATE DATABASE \"$DB_NAME\";"

SQL_FILES=(
  "001_init_schema.sql"
  "002_security_tables.sql"
  "003_transaksi_tables.sql"
  "004_operasional_tables.sql"
  "005_indexes.sql"
  "006_sync_constraints.sql"
  "007_sync_infrastructure.sql"
  "008_sync_triggers.sql"
  "009_sync_columns.sql"
  "010_widen_text_columns.sql"
)

echo "==> Apply schema & tabel..."
APPLIED=0
for file in "${SQL_FILES[@]}"; do
  if [[ -f "${SCRIPT_DIR}/${file}" ]]; then
    echo "   -> ${file}"
    psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" \
      -v ON_ERROR_STOP=1 -f "${SCRIPT_DIR}/${file}"
    APPLIED=$((APPLIED + 1))
  else
    echo "   !! File tidak ditemukan: ${file} (dilewati)"
  fi
done
echo "==> ${APPLIED} file SQL berhasil diterapkan."

# ============================================================
# Verifikasi kolom sync wajib ada
# [FOKUS A] Schema transaksi.* hanya memuat 5 entitas fisik:
#   staging_master, termin, agen, customer, batch.
# Tabel downstream lama (penjualan/invoice/pembayaran/komisi/piutang/
# pendapatan) di-DROP CASCADE di 003 dan TIDAK diperiksa di sini.
# ============================================================
echo "==> Verifikasi kolom sync (_sync_hash/_sync_updated_at/_sync_origin)..."
MISSING=$(psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" \
  -tA -v ON_ERROR_STOP=1 <<'SQL'
WITH expected(schema_name, table_name) AS (
  VALUES
    ('security','users'), ('security','role'), ('security','permission'),
    ('security','role_permission'), ('security','user_role'),
    ('security','user_scope'), ('security','audit_log'),
    ('security','request'), ('security','output'), ('security','chat_log'),
    ('security','setting'), ('security','reference'),
    ('transaksi','staging_master'), ('transaksi','termin'),
    ('transaksi','agen'), ('transaksi','customer'), ('transaksi','batch'),
    ('operasional','produksi'), ('operasional','cctv'),
    ('operasional','pengiriman'), ('operasional','riject')
),
needed(col) AS (VALUES ('_sync_updated_at'), ('_sync_hash'), ('_sync_origin'))
SELECT e.schema_name || '.' || e.table_name || ':' || n.col
FROM expected e
CROSS JOIN needed n
LEFT JOIN information_schema.columns c
  ON c.table_schema = e.schema_name
 AND c.table_name   = e.table_name
 AND c.column_name  = n.col
WHERE c.column_name IS NULL
ORDER BY 1;
SQL
)

if [[ -n "$MISSING" ]]; then
  echo "   !! Kolom sync berikut belum ada di database '$DB_NAME':"
  echo "$MISSING" | sed 's/^/      - /'
  exit 2
fi
echo "   OK: semua kolom sync tersedia."

echo "==> Selesai. Database '$DB_NAME' berhasil dibuat ulang dan schema sync lengkap."