# /home/nitesane98/Documents/Sistadim-ERP/src/database/gateways/singleton.py
"""Factory singleton gateway utama — PostgreSQL.

Menggantikan GoogleSheetsApiClient sebagai gateway FastAPI.
Google Sheets tidak lagi dipanggil langsung oleh service/repository;
ia hanya diakses oleh modul sync (src/sync/*).
"""
from __future__ import annotations

import logging
import threading

from src.database.gateways.base import BaseGateway

logger = logging.getLogger(__name__)

_gateway: BaseGateway | None = None
_lock = threading.Lock()


def _build_gateway() -> BaseGateway:
    """Bangun gateway tunggal (PostgreSQL).

    Fail-fast: bila engine tidak dapat dibuat, exception dipropagasikan
    saat startup sehingga sistem tidak berjalan tanpa backend data.
    """
    from src.database.connection import pg_engine
    from src.database.gateways.postgres_gateway import PostgresGateway

    client = PostgresGateway(pg_engine)
    logger.info("Gateway aktif: PostgreSQL (primary).")
    return client


def get_gateway() -> BaseGateway:
    global _gateway
    if _gateway is None:
        with _lock:
            if _gateway is None:
                _gateway = _build_gateway()
    return _gateway


def clear_gateway_cache() -> None:
    global _gateway
    with _lock:
        _gateway = None


# Alias kompatibilitas untuk:
#   from src.database.gateways.singleton import singleton
singleton = get_gateway


__all__ = ["get_gateway", "clear_gateway_cache", "singleton"]