# /home/nitesane98/Documents/Sistadim-ERP/src/adapters/spreadsheet_b/__init__.py
"""Adapter Spreadsheet B → PostgreSQL (schema transaksi.*).

Sejak migrasi ke PostgreSQL, modul ini tidak lagi menjadi klien
Sheets. Implementasi PostgreSQL-native ada di `transaksi.py`.
"""
from __future__ import annotations

from . import transaksi

# Re-export kompatibilitas untuk konsumen lama yang masih meng-import
# dari `src.adapters.spreadsheet_b` secara langsung.
from .transaksi import (  # noqa: F401
    AGENT_SHEETS,
    CIPONDOH_SUB_AGENTS,
    HEADER_ALIASES,
    LedgerRow,
    BSheetDiscovery,
    BCustomerLedger,
    BInvoiceLedgerAdapter,
    BPaymentLedgerAdapter,
    BCommissionLedgerAdapter,
    BSalesLedgerAdapter,
    norm,
    exact_text,
    dec,
    pick,
    row_total,
    write_row,
    require_header,
)

__all__ = [
    "transaksi",
    "AGENT_SHEETS",
    "CIPONDOH_SUB_AGENTS",
    "HEADER_ALIASES",
    "LedgerRow",
    "BSheetDiscovery",
    "BCustomerLedger",
    "BInvoiceLedgerAdapter",
    "BPaymentLedgerAdapter",
    "BCommissionLedgerAdapter",
    "BSalesLedgerAdapter",
    "norm",
    "exact_text",
    "dec",
    "pick",
    "row_total",
    "write_row",
    "require_header",
]