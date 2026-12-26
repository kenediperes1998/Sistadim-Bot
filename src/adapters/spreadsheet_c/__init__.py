# /home/nitesane98/Documents/Sistadim-ERP/src/adapters/spreadsheet_c/__init__.py
"""Adapter Spreadsheet C → PostgreSQL (schema operasional.*).

Sejak migrasi ke PostgreSQL, modul ini tidak lagi menjadi klien
Sheets. Implementasi PostgreSQL-native ada di `operasional.py`.
"""
from __future__ import annotations

from . import operasional

# Re-export kompatibilitas untuk konsumen lama.
from .operasional import (  # noqa: F401
    SECTION_LABELS,
    COperationalAdapter,
    CLoadingAdapter,
    CProductionAdapter,
    CStockReconciliationAdapter,
    CDeliveryAdapter,
    CReturnAdapter,
)

__all__ = [
    "operasional",
    "SECTION_LABELS",
    "COperationalAdapter",
    "CLoadingAdapter",
    "CProductionAdapter",
    "CStockReconciliationAdapter",
    "CDeliveryAdapter",
    "CReturnAdapter",
]