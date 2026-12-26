# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/__init__.py
"""Repository package.

Re-export fasade dan alias canonical untuk seluruh entity ERP.
Point A.4–A.9 memetakan istilah English → Indonesia.
"""
from __future__ import annotations

# === [POINT A.9] Fasade CRUD PostgreSQL-native ===
from src.repositories.postgresql_crud import (
    PgCrudRepository,
    PostgreSQLCrud,
    PostgresqlCrudRepository,
)

# === [POINT A.4] payment → pembayaran ===
from src.repositories.pembayaran_repository import (
    PaymentRepository,
    PembayaranRepository,
)

# === [POINT A.5] receivable → pendapatan ===
from src.repositories.pendapatan_repository import (
    ReceivableRepository,
    PendapatanRepository,
)

# === [POINT A.6] delivery → pengiriman ===
from src.repositories.pengiriman_repository import (
    DeliveryRepository,
    PengirimanRepository,
)

# === [POINT A.7] production → produksi ===
from src.repositories.produksi_repository import (
    ProductionRepository,
    ProduksiRepository,
)

# === [POINT A.8] product → produk ===
from src.repositories.produk_repository import (
    ProductRepository,
    ProdukRepository,
)

__all__ = [
    # A.9
    "PostgreSQLCrud",
    "PgCrudRepository",
    "PostgresqlCrudRepository",
    # A.4
    "PaymentRepository",
    "PembayaranRepository",
    # A.5
    "ReceivableRepository",
    "PendapatanRepository",
    # A.6
    "DeliveryRepository",
    "PengirimanRepository",
    # A.7
    "ProductionRepository",
    "ProduksiRepository",
    # A.8
    "ProductRepository",
    "ProdukRepository",
]