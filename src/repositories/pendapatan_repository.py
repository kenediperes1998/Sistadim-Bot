# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/pendapatan_repository.py
"""Compatibility facade; piutang diturunkan dari ledger invoice/payment
Spreadsheet B.

[FIX IMPORT-CASCADE] Modul ini WAJIB mendefinisikan `ReceivableRepository`
dan alias `PendapatanRepository` karena `src/repositories/__init__.py`
mengimpornya secara eksplisit. Hilangnya salah satu simbol membuat
SELURUH paket `src.repositories` gagal diimpor (cascade failure) —
termasuk penjualan_repository, pembayaran_repository, pengiriman_repository,
dan produksi_repository.

Kelas ini adalah fasade read-only; tidak ada tabel fisik `receivable`.
Semua data dihitung dari ledger B via `ReceivableService`.
"""
from __future__ import annotations

# [FIX C-05] Modul aktual adalah `pendapatan_service`.
from src.services.pendapatan_service import ReceivableService


class ReceivableRepository:
    """Compatibility facade; piutang diturunkan dari ledger invoice/payment Spreadsheet B."""

    WORKSHEET_NAME = None
    ID_COLUMN = 'receivable_id'
    DATE_COLUMN = 'tanggal'

    def __init__(self, repository=None, service=None):
        self.service = service or ReceivableService()

    def sheets(self):
        return self.service.invoice.list_sheets()

    def all(self):
        return [self.service.summary(s) for s in self.sheets()]

    def headers(self):
        return [
            'sheet',
            'invoice_count',
            'invoice_total',
            'payment_total',
            'outstanding',
        ]

    def get_by_id(self, value):
        raise ValueError(
            'Piutang adalah data derivasi ledger B dan tidak memiliki '
            'worksheet receivable terpisah. Perlu verifikasi.'
        )


# === [POINT A.5] Alias: receivable → pendapatan ===
PendapatanRepository = ReceivableRepository


__all__ = ["ReceivableRepository", "PendapatanRepository"]