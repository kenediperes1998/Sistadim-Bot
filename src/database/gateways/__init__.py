# /home/nitesane98/Documents/Sistadim-ERP/src/database/gateways/__init__.py
"""Gateway registry.

Gateway menyediakan abstraksi sumber data:
  - PostgresGateway : PostgreSQL (sumber utama, dipakai FastAPI).
  - GoogleSheetsApiClient : Google Sheets (dipakai modul sinkronisasi
                             di src/sync/*, bukan lagi oleh request path).

GoogleSheetsApiClient TIDAK dijadikan gateway aktif. Gateway aktif
selalu PostgresGateway (lihat singleton.py).
"""
from src.database.connection import pg_engine

from .postgres_gateway import PostgresGateway
from .singleton import singleton                       # noqa: F401


__all__ = [
    "PostgresGateway",
    "singleton",
    "build_postgres_gateway",
]


def build_postgres_gateway() -> PostgresGateway:
    """Factory cepat untuk repository / service.

    Catatan: ``PostgresGateway`` sekarang dibungkus engine tunggal;
    schema/table ditentukan per-request berdasarkan (source, worksheet),
    bukan lagi per-instance.
    """
    return PostgresGateway(pg_engine)