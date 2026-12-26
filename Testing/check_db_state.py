"""Diagnostik state database (read-only).

Pakai:
    python -m scripts.db.check_db_state
"""
from __future__ import annotations

import sys
from pathlib import Path

_THIS = Path(__file__).resolve()
_ROOT = _THIS.parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def main() -> None:
    with pg_engine.connect() as conn:
        # --- Server info -------------------------------------------------
        section("SERVER")
        for k in ("server_version", "server_encoding", "TimeZone",
                 "search_path", "standard_conforming_strings"):
            v = conn.execute(text(f"SHOW {k}")).scalar()
            print(f"  {k:30s} = {v}")
        cur = conn.execute(text(
            "SELECT current_database(), current_user, inet_server_addr(), "
            "       inet_server_port(), version()"
        )).one()
        print(f"  current_database               = {cur[0]}")
        print(f"  current_user                   = {cur[1]}")
        print(f"  inet_server_addr:port          = {cur[2]}:{cur[3]}")
        print(f"  version()                      = {cur[4].split(',')[0]}")

        # --- Extensions --------------------------------------------------
        section("EXTENSIONS")
        rows = conn.execute(text("""
            SELECT e.extname, n.nspname, e.extversion
              FROM pg_extension e
              JOIN pg_namespace n ON n.oid = e.extnamespace
             ORDER BY e.extname
        """)).all()
        for r in rows:
            print(f"  {r[0]:25s} schema={r[1]:15s} v{r[2]}")

        # --- Schemas -----------------------------------------------------
        section("SCHEMAS")
        rows = conn.execute(text("""
            SELECT nspname, pg_get_userbyid(nspowner) AS owner
              FROM pg_namespace
             WHERE nspname NOT LIKE 'pg_%'
               AND nspname <> 'information_schema'
             ORDER BY nspname
        """)).all()
        for r in rows:
            print(f"  {r[0]:20s} owner={r[1]}")

        # --- Tables per schema -------------------------------------------
        section("TABLES (BASE) PER SCHEMA")
        rows = conn.execute(text("""
            SELECT table_schema, count(*)
              FROM information_schema.tables
             WHERE table_type = 'BASE TABLE'
               AND table_schema NOT IN ('pg_catalog','information_schema')
             GROUP BY table_schema ORDER BY table_schema
        """)).all()
        for r in rows:
            print(f"  {r[0]:20s} {r[1]:5d} tabel")

        # --- Views -------------------------------------------------------
        section("VIEWS")
        rows = conn.execute(text("""
            SELECT schemaname, viewname FROM pg_views
             WHERE schemaname NOT IN ('pg_catalog','information_schema')
             ORDER BY 1, 2
        """)).all()
        for r in rows:
            print(f"  {r[0]}.{r[1]}")

        # --- sync.table_keys (kalau schema sync ada) ---------------------
        section("sync.table_keys")
        has_sync = conn.execute(text("""
            SELECT EXISTS (SELECT 1 FROM information_schema.tables
                            WHERE table_schema='sync' AND table_name='table_keys')
        """)).scalar()
        if has_sync:
            rows = conn.execute(text("""
                SELECT schema_name, table_name, source, read_only,
                       array_length(key_columns, 1) AS nkeys
                  FROM sync.table_keys
                 ORDER BY source, schema_name, table_name
            """)).all()
            print(f"  total: {len(rows)} entri")
            for r in rows:
                ro = "RO" if r.read_only else "  "
                print(f"  [{r.source}] {r.schema_name}.{r.table_name:20s} "
                      f"{r.nkeys} keys  {ro}")
        else:
            print("  (tabel belum ada — fresh DB)")

        # --- sync.metrics ------------------------------------------------
        section("sync.metrics (jika ada)")
        has_metrics = conn.execute(text("""
            SELECT EXISTS (SELECT 1 FROM information_schema.views
                            WHERE table_schema='sync' AND table_name='metrics')
        """)).scalar()
        if has_metrics:
            row = conn.execute(text("SELECT * FROM sync.metrics")).mappings().one()
            for k, v in row.items():
                print(f"  {k:25s} = {v}")
        else:
            print("  (view belum ada)")

        # --- Trigger counts ---------------------------------------------
        section("TRIGGER trg_sync_outbox")
        rows = conn.execute(text("""
            SELECT n.nspname, cl.relname
              FROM pg_trigger tg
              JOIN pg_class cl    ON cl.oid = tg.tgrelid
              JOIN pg_namespace n ON n.oid  = cl.relnamespace
             WHERE tg.tgname = 'trg_sync_outbox'
               AND NOT tg.tgisinternal
             ORDER BY 1, 2
        """)).all()
        print(f"  total: {len(rows)} trigger")
        for r in rows:
            print(f"  {r[0]}.{r[1]}")


if __name__ == "__main__":
    main()