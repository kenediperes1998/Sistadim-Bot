# /home/nitesane98/Documents/Sistadim-ERP/src/database/connection.py
"""Koneksi database.

Menyediakan:
  - pg_engine            : SQLAlchemy engine ke PostgreSQL (sumber utama).
  - get_engine()         : akses cepat engine PostgreSQL.
  - get_database_client(): gateway tunggal (PostgreSQL) — kompatibilitas
                           untuk seluruh modul downstream yang sebelumnya
                           memakai Google Sheets API.
  - circuit_is_open()    : kompatibilitas (PostgreSQL = False).

Koneksi Google Sheets TIDAK dihapus — dipakai oleh modul sinkronisasi
(src/sync/sheets_client.py) dengan service account yang sudah ada.
"""
from __future__ import annotations

import logging
import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

log = logging.getLogger(__name__)


# ----------------------------------------------------------------------
# PostgreSQL engine (sumber utama data)
# ----------------------------------------------------------------------
def _resolve_pg_dsn() -> str:
    """[FIX P0-05] Single source of truth via settings.pg_dsn.

    Prioritas: settings.pg_dsn → PG_DSN → SYNC_PG_DSN → default
    (default disamakan dengan env.txt).
    """
    try:
        from src.config.settings import settings
        dsn = getattr(settings, "pg_dsn", None)
        if dsn:
            return str(dsn)
    except Exception:  # noqa: BLE001
        pass

    return (
        os.getenv("PG_DSN")
        or os.getenv("SYNC_PG_DSN")
        or "postgresql+psycopg://erp_admin:myproject2026@localhost:5432/erp_sistadim"
    )


def _build_pg_engine() -> Engine:
    dsn = _resolve_pg_dsn()
    engine = create_engine(
        dsn,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        future=True,
    )
    log.info("PostgreSQL engine siap.")
    return engine


pg_engine: Engine = _build_pg_engine()


def get_engine() -> Engine:
    """Ambil engine PostgreSQL."""
    return pg_engine


# ----------------------------------------------------------------------
# GATEWAY SINGLETON (kompatibilitas get_database_client)
# ----------------------------------------------------------------------

def get_database_client():
    """Ambil gateway tunggal (PostgreSQL) sebagai BaseGateway."""
    from src.database.gateways.singleton import get_gateway
    return get_gateway()


def reset_database_client() -> None:
    """Reset singleton gateway (untuk test / shutdown)."""
    from src.database.gateways.singleton import clear_gateway_cache
    clear_gateway_cache()


# ----------------------------------------------------------------------
# KOMPATIBILITAS DIAGNOSTIC / CIRCUIT (sekarang PostgreSQL)
# ----------------------------------------------------------------------

def circuit_is_open() -> bool:
    """Cek status circuit gateway (selalu False untuk PostgreSQL)."""
    try:
        client = get_database_client()
        return bool(client.is_open())
    except Exception:  # noqa: BLE001
        return False


def get_database_health() -> dict:
    """Health check gateway PostgreSQL."""
    client = get_database_client()
    return client.health()


def get_database_diagnostics(source: str) -> list[str]:
    """Daftar worksheet/tabel yang dilayani gateway untuk source A/B/C."""
    client = get_database_client()
    return list(
        client.request("LIST_SHEETS", "", source=source) or []
    )


def get_database_headers(source: str, worksheet: str) -> list[str]:
    """Header kolom worksheet/tabel gateway untuk source A/B/C."""
    client = get_database_client()
    return list(
        client.request(
            "HEADERS",
            worksheet,
            source=source,
            worksheet=worksheet,
        ) or []
    )


__all__ = [
    "pg_engine",
    "get_engine",
    "get_database_client",
    "reset_database_client",
    "circuit_is_open",
    "get_database_health",
    "get_database_diagnostics",
    "get_database_headers",
]