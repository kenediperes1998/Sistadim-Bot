# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/invoice_repository.py
from __future__ import annotations

from typing import Any

from src.adapters.spreadsheet_b.transaksi import BInvoiceLedgerAdapter


class InvoiceRepository:
    """Compatibility facade untuk invoice dari ledger PostgreSQL (transaksi.*).

    Tidak ada worksheet dB_invoice pada arsitektur final.
    """

    WORKSHEET_NAME = None
    ID_COLUMN = 'invoice_id'
    DATE_COLUMN = 'tanggal_invoice'
    DUE_DATE_COLUMN = 'tanggal_jatuh_tempo'

    def __init__(self, repository=None, query=None, adapter=None):
        self.adapter = adapter or BInvoiceLedgerAdapter()

    def sheets(self):
        return self.adapter.list_sheets()

    def all(self):
        return self.adapter.list_sheets() and self._all()

    def _all(self):
        return [batch for sheet in self.adapter.list_sheets()
                for batch in self.adapter.batches(sheet)]

    def headers(self):
        return ['source', 'sheet', 'start_row', 'end_row', 'transaction_count',
                'invoice_batch_size', 'total', 'invoice_marker', 'due_note']

    def get_by_date(self, date):
        return [r for r in self.all()
                if str(date or '').strip() in str(r.get('invoice_marker', ''))
                or str(date or '').strip() in str(r.get('due_note', ''))]

    def get_by_due_date(self, due_date):
        return self.get_by_date(due_date)

    def get_by_id(self, invoice_id):
        raise ValueError(
            'Invoice berasal dari ledger PostgreSQL dan tidak memiliki '
            'lookup invoice_id fisik pada adapter saat ini. Perlu verifikasi.'
        )

    def insert(self, data):
        raise ValueError(
            'CREATE invoice langsung tidak diizinkan; invoice harus terbentuk '
            'dari transaksi yang eligible dan Invoice Gate.'
        )

    def update_by_id(self, invoice_id, data):
        raise ValueError(
            'UPDATE invoice langsung tidak diizinkan; gunakan alur bisnis invoice.'
        )

    def delete_by_id(self, invoice_id):
        raise ValueError(
            'DELETE invoice tidak diizinkan; pembatalan harus melalui '
            'void/reversal sesuai business logic.'
        )