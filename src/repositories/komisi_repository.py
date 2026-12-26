# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/komisi_repository.py
from __future__ import annotations

from src.adapters.spreadsheet_b.transaksi import BCommissionLedgerAdapter


class CommissionRepository:
    """Compatibility facade untuk komisi dari PostgreSQL (transaksi.*)."""

    WORKSHEET_NAME = None
    ID_COLUMN = 'commission_id'
    TRANSACTION_COLUMN = 'transaction_id'

    def __init__(self, repository=None, query=None, adapter=None):
        self.adapter = adapter or BCommissionLedgerAdapter()

    def sheets(self):
        return self.adapter.client.request('LIST_SHEETS', '', source='B') or []

    def all(self):
        return [x for s in self.sheets() for x in self.adapter.calculate(s)]

    def headers(self):
        return ['sheet', 'row_number', 'rate', 'nominal', 'paid', 'balance', 'data']

    def get_by_id(self, value):
        raise ValueError(
            'Komisi merupakan data derivasi ledger PostgreSQL; '
            'lookup commission_id belum tersedia. Perlu verifikasi.'
        )

    def get_by_transaction(self, value):
        return []

    def create(self, data):
        raise ValueError(
            'CREATE komisi langsung tidak diizinkan; '
            'komisi harus berasal dari transaksi eligible.'
        )

    def update(self, value, data):
        raise ValueError(
            'UPDATE komisi langsung tidak diizinkan; gunakan workflow komisi.'
        )

    def delete(self, value):
        raise ValueError(
            'DELETE komisi tidak diizinkan; gunakan CANCEL/reversal.'
        )