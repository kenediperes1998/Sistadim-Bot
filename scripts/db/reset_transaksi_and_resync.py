# /home/nitesane98/Documents/Sistadim-ERP/scripts/db/reset_transaksi_and_resync.py
"""Reset tabel transaksi.* dan operasional.*, lalu pull ulang dari Sheets.

Penggunaan (dari root project):

    # Dry-run (lihat berapa baris akan dihapus; tidak menulis apa pun)
    python -m scripts.db.reset_transaksi_and_resync --dry-run

    # Hapus semua baris + resync (A/B/C)
    python -m scripts.db.reset_transaksi_and_resync --yes

    # Hapus hanya tabel transaksi.* (tanpa operasional)
    python -m scripts.db.reset_transaksi_and_resync --yes --scope transaksi

    # Hapus hanya tabel operasional.*
    python -m scripts.db.reset_transaksi_and_resync --yes --scope operasional

    # Skip pull setelah hapus
    python -m scripts.db.reset_transaksi_and_resync --yes --no-pull

Peringatan:
  - Operasi ini MENGHAPUS seluruh baris tabel target. Tidak ada rollback
    otomatis. Pastikan backup PostgreSQL sudah ada (pg_dump) sebelum
    menjalankan dengan --yes.
  - Skrip akan menolak berjalan bila sumber Sheets tidak dapat diakses
    (fail-fast) supaya tidak menghasilkan database kosong.

[FIX-INTEGRASI-5] `_reset_sequences` sebelumnya menargetkan tabel
downstream lama (penjualan/piutang/invoice/pembayaran/pendapatan/komisi)
yang sudah di-DROP CASCADE di scripts/db/003_transaksi_tables.sql.
Sekarang hanya tabel fisik yang benar-benar ada di schema transaksi.*
dan operasional.*.
"""
from __future__ import annotations

import argparse
import logging
import sys

from sqlalchemy import text

from src.database.connection import pg_engine
from src.sync.config import validate_credentials
from src.sync.idempotency import IdempotencyStore
from src.sync.mapping import B_TARGETS, C_TARGETS
from src.sync.outbox import OutboxRepository
from src.sync.sheets_client import SheetsClient
from src.sync.config import SOURCE_TO_ID
from src.sync.upsert_engine import UpsertEngine


log = logging.getLogger("reset_transaksi_and_resync")


_SCHEMA_TABLES: dict[str, dict[str, tuple[str, str]]] = {
    "transaksi": {
        name: (info["schema"], info["table"])
        for name, info in B_TARGETS.items()
    },
    "operasional": {
        name: (info["schema"], info["table"])
        for name, info in C_TARGETS.items()
    },
}


def _count(schema: str, table: str) -> int:
    with pg_engine.connect() as conn:
        return int(
            conn.execute(
                text(f'SELECT count(*) FROM "{schema}"."{table}"')
            ).scalar_one()
        )


def _delete_all(schema: str, table: str) -> int:
    with pg_engine.begin() as conn:
        res = conn.execute(text(f'DELETE FROM "{schema}"."{table}"'))
        return int(res.rowcount or 0)


# ============================================================
# [FIX-INTEGRASI-5] Reset IDENTITY column untuk tabel yang masih ada.
# - transaksi.staging_master → master_id  (IDENTITY)
# - transaksi.termin         → termin_id  (IDENTITY)
# - transaksi.agen           → agen_id    (IDENTITY)
# - transaksi.customer       → customer_id(IDENTITY)
# - transaksi.batch          → (PK VARCHAR, tidak ada identity)
# - operasional.*            → _row_id    (BIGSERIAL)
# ============================================================
_TRANSAKSI_IDENTITY_COLUMNS: dict[str, str] = {
    "staging_master": "master_id",
    "termin":         "termin_id",
    "agen":           "agen_id",
    "customer":       "customer_id",
    # batch.batch_id adalah VARCHAR PK → tidak ada sequence.
}

_OPERASIONAL_IDENTITY_COLUMNS: dict[str, str] = {
    "produksi":    "_row_id",
    "cctv":        "_row_id",
    "pengiriman":  "_row_id",
    "riject":      "_row_id",
}


def _reset_sequences() -> None:
    """Reset IDENTITY column untuk tabel fisik yang masih ada. Idempotent."""
    with pg_engine.begin() as conn:
        for table, column in _TRANSAKSI_IDENTITY_COLUMNS.items():
            try:
                conn.execute(text(
                    f'ALTER TABLE transaksi."{table}" '
                    f'ALTER COLUMN "{column}" RESTART WITH 1'
                ))
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "Skip reset sequence transaksi.%s.%s: %s",
                    table, column, exc,
                )
        for table, column in _OPERASIONAL_IDENTITY_COLUMNS.items():
            try:
                conn.execute(text(
                    f'ALTER TABLE operasional."{table}" '
                    f'ALTER COLUMN "{column}" RESTART WITH 1'
                ))
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "Skip reset sequence operasional.%s.%s: %s",
                    table, column, exc,
                )


def _parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dry-run", action="store_true",
                   help="Tampilkan jumlah baris tanpa menghapus.")
    p.add_argument("--yes", action="store_true",
                   help="Konfirmasi: HAPUS semua baris.")
    p.add_argument("--scope", choices=["transaksi", "operasional", "all"],
                   default="all",
                   help="Pilih schema yang direset (default: all).")
    p.add_argument("--no-pull", action="store_true",
                   help="Skip pull ulang setelah hapus.")
    p.add_argument("--reset-sequences", action="store_true",
                   help="Reset IDENTITY column (master_id/termin_id/...).")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = _parse_args(argv if argv is not None else sys.argv[1:])

    scopes = ["transaksi", "operasional"] if args.scope == "all" else [args.scope]

    if not args.dry_run and not args.no_pull:
        try:
            validate_credentials()
            for src, sid in SOURCE_TO_ID.items():
                if sid:
                    SheetsClient(sid).title()
        except Exception as exc:
            log.error("Sumber Sheets tidak dapat diakses: %s", exc)
            return 2

    total_deleted = 0
    for scope in scopes:
        for name, (schema, table) in _SCHEMA_TABLES[scope].items():
            before = _count(schema, table)
            if args.dry_run:
                log.info("[DRY] %s.%s: %d baris akan dihapus.", schema, table, before)
                continue
            if not args.yes:
                log.warning("Butuh --yes untuk benar-benar menghapus.")
                return 1
            deleted = _delete_all(schema, table)
            total_deleted += deleted
            log.info("DEL %s.%s: %d baris dihapus (sebelumnya %d).",
                     schema, table, deleted, before)

    if args.dry_run:
        return 0

    if args.reset_sequences:
        _reset_sequences()
        log.info("IDENTITY column direset.")

    if args.no_pull:
        log.info("Selesai. --no-pull dipilih, tidak ada pull.")
        return 0

    clients = {
        src: SheetsClient(sid) for src, sid in SOURCE_TO_ID.items() if sid
    }
    engine = UpsertEngine(
        pg_engine,
        clients,
        IdempotencyStore(pg_engine),
        OutboxRepository(pg_engine),
    )
    for src in ("A", "B", "C"):
        if src not in clients:
            continue
        try:
            n = engine.pull_source(src)
            log.info("PULL %s selesai: %d baris berubah.", src, n)
        except Exception as exc:
            log.exception("pull_source('%s') gagal: %s", src, exc)
    for a in engine.anomalies:
        log.warning("ANOMALI: %s", a)

    log.info("Selesai. Total dihapus=%d.", total_deleted)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())