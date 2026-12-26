# /home/nitesane98/Documents/Sistadim-ERP/scripts/db/drive_watch_setup.py
"""Registrasi tabel + trigger outbox + seluruh migrasi schema (idempotent).

Penggunaan (dari root project):
    # Cek dulu apa yang akan berubah (tanpa apply):
    python -m scripts.db.drive_watch_setup --check

    # Apply perubahan (default):
    python -m scripts.db.drive_watch_setup

    # Izinkan operasi destruktif pada tabel berisi data:
    python -m scripts.db.drive_watch_setup --force

    # Jalankan hanya file tertentu:
    python -m scripts.db.drive_watch_setup --only 007_sync_infrastructure.sql 008_sync_triggers.sql

    # Skip file tertentu:
    python -m scripts.db.drive_watch_setup --skip 003_transaksi_tables.sql

Alur kerja:
    1. Snapshot state DB saat ini (schemas, tables, columns, constraints,
       indexes, triggers, views, functions, sync.table_keys, extensions).
    2. Simulasi: jalankan semua SQL di transaction yang di-rollback, ambil
       snapshot state target. Ini memberikan diff AKURAT (bukan parsing SQL).
    3. Diff: tampilkan ringkasan sebelum vs sesudah.
    4. Safety check: DROP TABLE yang masih berisi baris dan shrink kolom
       memerlukan --force. Data existing yang tidak berubah tidak disentuh
       karena SQL files sendiri sudah idempotent (IF NOT EXISTS / DO $$).
    5. Apply: jalankan SQL files. Default satu transaction atomik
       (--no-atomic untuk per-file transaction).
    6. Verify: bandingkan state post-apply vs hasil simulasi.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# [FIX PATH] Bootstrap: pastikan project root ada di sys.path SEBELUM
# import apapun yang bergantung pada `src`.
# ---------------------------------------------------------------------------
_THIS_FILE = Path(__file__).resolve()
_PROJECT_ROOT = _THIS_FILE.parents[2]   # scripts/db/drive_watch_setup.py → root
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from sqlalchemy import text  # noqa: E402

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("drive_watch_setup")

SQL_DIR = _PROJECT_ROOT / "scripts" / "db"


# ===========================================================================
# CLI
# ===========================================================================
def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="drive_watch_setup",
        description="Terapkan seluruh migrasi SQL (idempotent, safety-checked).",
    )
    p.add_argument("--check", "--dry-run", dest="check", action="store_true",
                   help="Pre-flight saja: hitung diff, jangan apply apa pun.")
    p.add_argument("--force", "-f", action="store_true",
                   help="Izinkan operasi destruktif pada tabel berisi data.")
    p.add_argument("--only", nargs="+", metavar="FILE", default=None,
                   help="Hanya jalankan file SQL tertentu (nama file / basename).")
    p.add_argument("--skip", nargs="+", metavar="FILE", default=None,
                   help="Lewati file SQL tertentu (nama file / basename).")
    p.add_argument("--no-atomic", dest="no_atomic", action="store_true",
                   help="Per-file transaction (default: satu transaction untuk semua).")
    p.add_argument("--no-row-counts", dest="no_row_counts", action="store_true",
                   help="Skip hitung row count (lebih cepat, safety check dilemahkan).")
    p.add_argument("--verbose", "-v", action="store_true", help="Debug logging.")
    p.add_argument("--quiet", "-q", action="store_true", help="Hanya warning/error.")
    return p.parse_args(argv)


def _resolve_sql_files(args: argparse.Namespace) -> list[Path]:
    files = sorted(SQL_DIR.glob("*.sql"))
    if args.only:
        wanted = {Path(f).name for f in args.only}
        files = [p for p in files if p.name in wanted]
    if args.skip:
        skipped = {Path(f).name for f in args.skip}
        files = [p for p in files if p.name not in skipped]
    return files


# ===========================================================================
# Snapshot
# ===========================================================================
def _fetch_all(conn, sql: str, **params) -> list[dict]:
    return [dict(row._mapping) for row in conn.execute(text(sql), params)]


def _existing_schemas(conn) -> list[str]:
    """Schema user (bukan sistem), untuk membangun `search_path` gabungan.

    Dipakai oleh `_execute_files()` supaya setiap file SQL dieksekusi
    dengan `search_path` yang menyertakan SEMUA schema project
    (security, transaksi, operasional, sync, ...). Ini penting agar
    file yang lupa `SET search_path` sendiri — seperti
    `005_indexes.sql` yang membuat index `gin_trgm_ops` — tetap bisa
    resolve operator class `gin_trgm_ops` yang tinggal di schema
    `security` (tempat `pg_trgm` dipasang oleh `002_security_tables.sql`).
    """
    rows = conn.execute(text("""
        SELECT nspname FROM pg_namespace
         WHERE nspname NOT LIKE 'pg_%'
           AND nspname <> 'information_schema'
         ORDER BY nspname
    """)).all()
    return [r[0] for r in rows]


def snapshot_db(conn, *, include_row_counts: bool = True) -> dict:
    """Ambil snapshot state DB yang relevan untuk migrasi."""
    snap: dict = {
        "schemas": set(),
        "extensions": set(),
        "tables": {},         # "schema.table" -> {type, row_count}
        "columns": {},        # (schema.table, col) -> {type, max_length, nullable, default}
        "constraints": {},    # (schema.table, name) -> {type, def}
        "indexes": {},        # (schema.table, name) -> {def}
        "triggers": {},       # (schema.table, name) -> {def}
        "views": set(),       # "schema.view"
        "functions": set(),   # "schema.fn(args)"
        "sync_table_keys": {},  # "schema.table" -> {key_columns, sheet_name, source, read_only}
    }

    for r in _fetch_all(conn, """
        SELECT nspname FROM pg_namespace
         WHERE nspname NOT LIKE 'pg_%' AND nspname <> 'information_schema'
    """):
        snap["schemas"].add(r["nspname"])

    try:
        for r in _fetch_all(conn, "SELECT extname FROM pg_extension"):
            snap["extensions"].add(r["extname"])
    except Exception:  # pragma: no cover
        pass

    for r in _fetch_all(conn, """
        SELECT table_schema, table_name, table_type
          FROM information_schema.tables
         WHERE table_schema NOT IN ('pg_catalog','information_schema')
    """):
        key = f"{r['table_schema']}.{r['table_name']}"
        snap["tables"][key] = {"type": r["table_type"], "row_count": None}
        if include_row_counts and r["table_type"] == "BASE TABLE":
            try:
                cnt = conn.execute(text(
                    f'SELECT count(*) FROM "{r["table_schema"]}"."{r["table_name"]}"'
                )).scalar()
                snap["tables"][key]["row_count"] = int(cnt or 0)
            except Exception:
                pass

    for r in _fetch_all(conn, """
        SELECT table_schema, table_name, column_name, data_type,
               character_maximum_length, is_nullable, column_default
          FROM information_schema.columns
         WHERE table_schema NOT IN ('pg_catalog','information_schema')
    """):
        key = (f"{r['table_schema']}.{r['table_name']}", r["column_name"])
        snap["columns"][key] = {
            "type": r["data_type"],
            "max_length": r["character_maximum_length"],
            "nullable": r["is_nullable"],
            "default": r["column_default"],
        }

    for r in _fetch_all(conn, """
        SELECT n.nspname AS s, cl.relname AS t, co.conname AS cn,
               co.contype AS ct, pg_get_constraintdef(co.oid) AS def
          FROM pg_constraint co
          JOIN pg_class cl     ON cl.oid = co.conrelid
          JOIN pg_namespace n  ON n.oid  = cl.relnamespace
         WHERE n.nspname NOT IN ('pg_catalog','information_schema')
    """):
        snap["constraints"][(f"{r['s']}.{r['t']}", r["cn"])] = {
            "type": r["ct"], "def": r["def"],
        }

    for r in _fetch_all(conn, """
        SELECT schemaname, tablename, indexname, indexdef
          FROM pg_indexes
         WHERE schemaname NOT IN ('pg_catalog','information_schema')
    """):
        snap["indexes"][(f"{r['schemaname']}.{r['tablename']}", r["indexname"])] = {
            "def": r["indexdef"],
        }

    for r in _fetch_all(conn, """
        SELECT n.nspname AS s, cl.relname AS t, tg.tgname AS tn,
               pg_get_triggerdef(tg.oid) AS def
          FROM pg_trigger tg
          JOIN pg_class cl     ON cl.oid = tg.tgrelid
          JOIN pg_namespace n  ON n.oid  = cl.relnamespace
         WHERE NOT tg.tgisinternal
           AND n.nspname NOT IN ('pg_catalog','information_schema')
    """):
        snap["triggers"][(f"{r['s']}.{r['t']}", r["tn"])] = {"def": r["def"]}

    for r in _fetch_all(conn, """
        SELECT schemaname, viewname FROM pg_views
         WHERE schemaname NOT IN ('pg_catalog','information_schema')
    """):
        snap["views"].add(f"{r['schemaname']}.{r['viewname']}")

    for r in _fetch_all(conn, """
        SELECT n.nspname AS s, p.proname AS fn,
               pg_get_function_identity_arguments(p.oid) AS args
          FROM pg_proc p
          JOIN pg_namespace n ON n.oid = p.pronamespace
         WHERE n.nspname NOT IN ('pg_catalog','information_schema')
    """):
        snap["functions"].add(f"{r['s']}.{r['fn']}({r['args']})")

    try:
        for r in _fetch_all(conn, """
            SELECT schema_name, table_name, key_columns, sheet_name,
                   source, read_only
              FROM sync.table_keys
        """):
            key = f"{r['schema_name']}.{r['table_name']}"
            snap["sync_table_keys"][key] = {
                "key_columns": list(r["key_columns"]),
                "sheet_name": r["sheet_name"],
                "source": r["source"],
                "read_only": bool(r["read_only"]),
            }
    except Exception:
        # Schema `sync` belum ada (fresh DB) → biarkan kosong.
        pass

    return snap


# ===========================================================================
# Diff & report
# ===========================================================================
def diff_snapshots(before: dict, after: dict) -> dict:
    d: dict = {
        "schemas_added": after["schemas"] - before["schemas"],
        "schemas_removed": before["schemas"] - after["schemas"],
        "extensions_added": after["extensions"] - before["extensions"],
        "tables_added": {},
        "tables_removed": {},
        "columns_added": {},
        "columns_removed": {},
        "columns_changed": {},
        "constraints_added": set(),
        "constraints_removed": set(),
        "indexes_added": set(),
        "indexes_removed": set(),
        "triggers_added": set(),
        "triggers_removed": set(),
        "views_added": after["views"] - before["views"],
        "views_removed": before["views"] - after["views"],
        "functions_added": after["functions"] - before["functions"],
        "functions_removed": before["functions"] - after["functions"],
        "sync_keys_added": set(),
        "sync_keys_removed": set(),
        "sync_keys_changed": {},
    }

    for k, v in after["tables"].items():
        if k not in before["tables"]:
            d["tables_added"][k] = v
    for k, v in before["tables"].items():
        if k not in after["tables"]:
            d["tables_removed"][k] = v

    for k, v in after["columns"].items():
        if k not in before["columns"]:
            d["columns_added"][k] = v
        elif before["columns"][k] != v:
            d["columns_changed"][k] = (before["columns"][k], v)
    for k, v in before["columns"].items():
        if k not in after["columns"]:
            d["columns_removed"][k] = v

    for k in after["constraints"]:
        if k not in before["constraints"]:
            d["constraints_added"].add(k)
    for k in before["constraints"]:
        if k not in after["constraints"]:
            d["constraints_removed"].add(k)

    for k in after["indexes"]:
        if k not in before["indexes"]:
            d["indexes_added"].add(k)
    for k in before["indexes"]:
        if k not in after["indexes"]:
            d["indexes_removed"].add(k)

    for k in after["triggers"]:
        if k not in before["triggers"]:
            d["triggers_added"].add(k)
    for k in before["triggers"]:
        if k not in after["triggers"]:
            d["triggers_removed"].add(k)

    for k, v in after["sync_table_keys"].items():
        if k not in before["sync_table_keys"]:
            d["sync_keys_added"].add(k)
        elif before["sync_table_keys"][k] != v:
            d["sync_keys_changed"][k] = (before["sync_table_keys"][k], v)
    for k in before["sync_table_keys"]:
        if k not in after["sync_table_keys"]:
            d["sync_keys_removed"].add(k)

    return d


def has_changes(d: dict) -> bool:
    return any(bool(v) for v in d.values())


def report_changes(d: dict, logger=log) -> list[str]:
    """Tampilkan diff. Return daftar warning destruktif (yang memblokir)."""
    warnings: list[str] = []
    if not has_changes(d):
        logger.info("Tidak ada perubahan.")
        return warnings

    if d["schemas_added"]:
        logger.info("[SCHEMA +] %s", ", ".join(sorted(d["schemas_added"])))
    if d["schemas_removed"]:
        logger.warning("[SCHEMA -] %s", ", ".join(sorted(d["schemas_removed"])))
    if d["extensions_added"]:
        logger.info("[EXTENSION +] %s", ", ".join(sorted(d["extensions_added"])))

    for tbl, info in sorted(d["tables_added"].items()):
        logger.info("[TABLE +] %s", tbl)
    for tbl, info in sorted(d["tables_removed"].items()):
        rows = info.get("row_count") or 0
        if rows > 0:
            logger.warning("[TABLE -] %s  ⚠ %d baris akan hilang", tbl, rows)
            warnings.append(f"DROP TABLE {tbl} ({rows} rows)")
        else:
            logger.info("[TABLE -] %s (kosong)", tbl)

    if d["columns_added"]:
        logger.info("[COLUMN +] %d", len(d["columns_added"]))
        for key, info in sorted(d["columns_added"].items()):
            logger.info("  + %s.%s %s", key[0], key[1], info["type"])
    if d["columns_removed"]:
        logger.warning("[COLUMN -] %d", len(d["columns_removed"]))
        for key in sorted(d["columns_removed"]):
            logger.warning("  - %s.%s", key[0], key[1])
    if d["columns_changed"]:
        logger.info("[COLUMN ~] %d", len(d["columns_changed"]))
        for key, (b, a) in sorted(d["columns_changed"].items()):
            b_len = b.get("max_length") or 0
            a_len = a.get("max_length") or 0
            if b_len and a_len and a_len < b_len:
                logger.warning("  ~ %s.%s: %s -> %s (SHRINK)",
                               key[0], key[1], b["type"], a["type"])
                warnings.append(f"SHRINK {key[0]}.{key[1]} ({b['type']} -> {a['type']})")
            else:
                logger.info("  ~ %s.%s: %s -> %s",
                            key[0], key[1], b["type"], a["type"])

    for label, added_key, removed_key in (
        ("CONSTRAINT", "constraints_added", "constraints_removed"),
        ("INDEX",      "indexes_added",     "indexes_removed"),
        ("TRIGGER",    "triggers_added",    "triggers_removed"),
    ):
        if d[added_key]:
            logger.info("[%s +] %d", label, len(d[added_key]))
            for (tbl, name) in sorted(d[added_key]):
                logger.info("  + %s  (%s)", name, tbl)
        if d[removed_key]:
            logger.info("[%s -] %d", label, len(d[removed_key]))
            for (tbl, name) in sorted(d[removed_key]):
                logger.info("  - %s  (%s)", name, tbl)

    if d["views_added"]:
        logger.info("[VIEW +] %s", ", ".join(sorted(d["views_added"])))
    if d["views_removed"]:
        logger.info("[VIEW -] %s", ", ".join(sorted(d["views_removed"])))
    if d["functions_added"]:
        logger.info("[FUNCTION +] %s", ", ".join(sorted(d["functions_added"])))
    if d["functions_removed"]:
        logger.info("[FUNCTION -] %s", ", ".join(sorted(d["functions_removed"])))
    if d["sync_keys_added"]:
        logger.info("[SYNC KEY +] %d", len(d["sync_keys_added"]))
        for k in sorted(d["sync_keys_added"]):
            logger.info("  + %s", k)
    if d["sync_keys_removed"]:
        logger.info("[SYNC KEY -] %d", len(d["sync_keys_removed"]))
        for k in sorted(d["sync_keys_removed"]):
            logger.info("  - %s", k)
    if d["sync_keys_changed"]:
        logger.info("[SYNC KEY ~] %d", len(d["sync_keys_changed"]))
        for k in sorted(d["sync_keys_changed"]):
            logger.info("  ~ %s", k)

    return warnings


# ===========================================================================
# Statement splitter
# ===========================================================================
def _split_statements(sql: str) -> list[str]:
    """Pisahkan per ';' pada level top-level (context-aware)."""
    out: list[str] = []
    buf: list[str] = []

    in_dollar = False
    in_line_comment = False
    in_block_comment = False
    in_single_quote = False
    in_double_quote = False

    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if (i + 1) < n else ""

        if not (in_line_comment or in_block_comment
                or in_single_quote or in_double_quote):
            if sql.startswith("$$", i):
                in_dollar = not in_dollar
                buf.append("$$")
                i += 2
                continue

        if not (in_dollar or in_line_comment or in_block_comment
                or in_single_quote or in_double_quote):
            if ch == "-" and nxt == "-":
                in_line_comment = True
                buf.append(ch); i += 1; continue

        if in_line_comment and ch == "\n":
            in_line_comment = False
            buf.append(ch); i += 1; continue

        if not (in_dollar or in_line_comment or in_block_comment
                or in_single_quote or in_double_quote):
            if ch == "/" and nxt == "*":
                in_block_comment = True
                buf.append(ch); i += 1; continue

        if in_block_comment and ch == "*" and nxt == "/":
            in_block_comment = False
            buf.append(ch); buf.append(nxt); i += 2; continue

        if not (in_dollar or in_line_comment or in_block_comment
                or in_single_quote or in_double_quote):
            if ch == "'":
                in_single_quote = True
                buf.append(ch); i += 1; continue

        if in_single_quote and ch == "'":
            if nxt == "'":
                buf.append(ch); buf.append(nxt); i += 2; continue
            in_single_quote = False
            buf.append(ch); i += 1; continue

        if not (in_dollar or in_line_comment or in_block_comment
                or in_single_quote or in_double_quote):
            if ch == '"':
                in_double_quote = True
                buf.append(ch); i += 1; continue

        if in_double_quote and ch == '"':
            if nxt == '"':
                buf.append(ch); buf.append(nxt); i += 2; continue
            in_double_quote = False
            buf.append(ch); i += 1; continue

        if ch == ";" and not (in_dollar or in_line_comment
                              or in_block_comment
                              or in_single_quote or in_double_quote):
            out.append("".join(buf))
            buf = []
            i += 1
            continue

        buf.append(ch)
        i += 1

    if buf:
        out.append("".join(buf))
    return out


def _execute_files(conn, files: list[Path], *, logger=log) -> None:
    for path in files:
        # [FIX-SEARCH-PATH-LEAK] Reset search_path tiap file agar
        # `SET search_path` session-level di file N tidak bocor ke
        # file N+1 (semua file dieksekusi dalam SATU transaction
        # pada mode atomik).
        #
        # WAJIB menyertakan SEMUA schema project (bukan hanya
        # `"$user", public`). Alasan konkret:
        #
        #   * `002_security_tables.sql` menjalankan
        #     `SET search_path TO security, public` lalu
        #     `CREATE EXTENSION IF NOT EXISTS pg_trgm` → extension
        #     `pg_trgm` terpasang di schema `security`.
        #
        #   * `005_indexes.sql` TIDAK punya `SET search_path` sendiri
        #     dan membuat:
        #         CREATE INDEX ... USING gin (phrase gin_trgm_ops)
        #     Operator class `gin_trgm_ops` didefinisikan oleh
        #     `pg_trgm` di schema `security`.
        #
        #   * `SET search_path` session-level dari 003
        #     (`transaksi, public`) dan 004 (`operasional, public`)
        #     bocor ke 005 dalam mode atomik → tanpa reset,
        #     `security` tidak ada di path → 005 gagal:
        #         operator class "gin_trgm_ops" does not exist
        #
        #   * `SET LOCAL` menimpa session-level SET selama transaksi
        #     berjalan, jadi aman dipakai walaupun file sebelumnya
        #     sudah `SET search_path`.
        schemas = _existing_schemas(conn)
        sp_parts = ['"$user"', "public"] + [
            f'"{s}"' for s in schemas if s != "public"
        ]
        conn.execute(text("SET LOCAL search_path TO " + ", ".join(sp_parts)))

        logger.info("  → %s", path.name)
        sql = path.read_text(encoding="utf-8")
        for idx, stmt in enumerate(_split_statements(sql), start=1):
            if not stmt.strip():
                continue
            try:
                conn.execute(text(stmt))
            except Exception as e:
                raise RuntimeError(
                    f"{path.name}: statement #{idx} gagal: {e}"
                ) from e


# ===========================================================================
# Main
# ===========================================================================
def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    elif args.quiet:
        logging.getLogger().setLevel(logging.WARNING)

    files = _resolve_sql_files(args)
    if not files:
        log.error("Tidak ada file SQL untuk dijalankan di %s", SQL_DIR)
        return 2
    log.info("SQL files (%d): %s", len(files), ", ".join(p.name for p in files))

    from src.database.connection import pg_engine

    # --- 1. Snapshot "before" --------------------------------------------
    log.info("Snapshot state DB saat ini...")
    with pg_engine.connect() as conn:
        before = snapshot_db(conn, include_row_counts=not args.no_row_counts)
    log.info(
        "Current: %d schemas, %d tables, %d columns, %d constraints, %d indexes",
        len(before["schemas"]), len(before["tables"]),
        len(before["columns"]), len(before["constraints"]),
        len(before["indexes"]),
    )

    # --- 2. Simulasi (jalankan SQL di transaction yang di-rollback) ------
    log.info("Simulasi penerapan (rollback setelah snapshot)...")
    try:
        with pg_engine.connect() as conn:
            trans = conn.begin()
            try:
                _execute_files(conn, files)
                simulated = snapshot_db(conn,
                                        include_row_counts=not args.no_row_counts)
            finally:
                trans.rollback()
    except Exception as e:
        log.error("Simulasi pre-flight GAGAL: %s", e)
        return 1

    changes = diff_snapshots(before, simulated)
    log.info("=== Pre-flight Diff ===")
    warnings = report_changes(changes)

    if not has_changes(changes):
        log.info("Database sudah up-to-date. Tidak ada yang perlu diterapkan.")
        return 0

    # --- 3. Keputusan -----------------------------------------------------
    if args.check:
        log.info("Mode --check: tidak ada perubahan yang diterapkan.")
        if warnings:
            log.warning("Catatan: %d operasi destruktif memerlukan --force "
                        "bila ingin di-apply.", len(warnings))
            return 1
        return 0

    if warnings and not args.force:
        log.error(
            "%d operasi destruktif pada data terdeteksi. "
            "Backup dulu, review diff di atas, lalu jalankan dengan --force.",
            len(warnings),
        )
        return 1

    # --- 4. Apply ---------------------------------------------------------
    log.info("=== Menerapkan %d file SQL (%s) ===",
             len(files), "per-file" if args.no_atomic else "atomik")
    try:
        if args.no_atomic:
            for path in files:
                with pg_engine.begin() as conn:
                    _execute_files(conn, [path])
        else:
            with pg_engine.begin() as conn:
                _execute_files(conn, files)
    except Exception as e:
        log.exception("Penerapan GAGAL: %s", e)
        return 1

    # --- 5. Verify --------------------------------------------------------
    log.info("Verifikasi state post-apply vs simulasi...")
    with pg_engine.connect() as conn:
        after = snapshot_db(conn, include_row_counts=not args.no_row_counts)

    drift = diff_snapshots(simulated, after)
    if has_changes(drift):
        log.warning("State post-apply BERBEDA dari simulasi pre-flight:")
        report_changes(drift)
        return 1

    log.info("Selesai. State DB sesuai simulasi — sukses.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())